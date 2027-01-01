// Local helper for gpt_uefi.py. The only output is an inherited anonymous pipe.
import AVFoundation
import Darwin
import Foundation
import ImageIO
import Vision

enum ScanError: Error { case input, video, payload }

// AVAssetReader returns encoded orientation, not the player's rotated view. Try the
// track transform first, then the other quarter turns for a rotated camera/panel.
func orientations(_ t: CGAffineTransform) -> [CGImagePropertyOrientation] {
    let mirrored = t.a * t.d < t.b * t.c
    var turns: [CGImagePropertyOrientation] = mirrored
        ? [.upMirrored, .rightMirrored, .downMirrored, .leftMirrored]
        : [.up, .right, .down, .left]
    let first = abs(t.a) >= abs(t.b) ? (t.a >= 0 ? 0 : 2) : (t.b >= 0 ? 1 : 3)
    turns.swapAt(0, mirrored ? (first + 2) % 4 : first)
    return turns
}

func scanFrame(_ image: CVPixelBuffer, _ turns: [CGImagePropertyOrientation], _ pipe: FileHandle) throws {
    for turn in turns {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        try VNImageRequestHandler(cvPixelBuffer: image, orientation: turn).perform([request])
        var found = false
        for code in request.results ?? [] {
            guard let text = code.payloadStringValue, text.utf8.starts(with: "MZ1:".utf8) else { continue }
            // An observation must never introduce a second line on the pipe.
            guard text.utf8.count <= 553, text.utf8.allSatisfy({ (33...126).contains($0) }) else {
                throw ScanError.payload
            }
            try pipe.write(contentsOf: Data((text + "\n").utf8))
            found = true
        }
        if found { return }
    }
}

@available(macOS 26.0, *)
func scan(_ url: URL, _ pipe: FileHandle) async throws {
    let info = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .volumeIsLocalKey,
                                               .isUbiquitousItemKey])
    guard info.isRegularFile == true, info.isSymbolicLink != true, info.volumeIsLocal == true,
          info.isUbiquitousItem != true else { throw ScanError.input }
    let asset = AVURLAsset(url: url, options: [
        AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue
    ])
    let tracks = try await asset.loadTracks(withMediaType: .video)
    guard !tracks.isEmpty else { throw ScanError.video }
    for track in tracks {
        let turns = orientations(try await track.load(.preferredTransform))
        let reader = try AVAssetReader(asset: asset)
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
        ])
        guard reader.canAdd(output) else { throw ScanError.video }
        let provider = reader.outputProvider(for: output)
        try reader.start()
        // No time-based sampling, downscaling, or early stop after a complete set.
        while let sample = try await provider.next() {
            if sample.sampleCount == 0 { continue } // marker-only sample
            try sample.withUnsafeSampleBuffer { buffer in
                try autoreleasepool {
                    guard let image = buffer.imageBuffer else { throw ScanError.video }
                    try scanFrame(image, turns, pipe)
                }
            }
        }
        guard reader.status == .completed else { throw ScanError.video }
    }
}

do {
    var info = stat()
    guard #available(macOS 26.0, *), CommandLine.arguments.count == 3,
          let fd = Int32(CommandLine.arguments[2]), fd > STDERR_FILENO,
          fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFIFO, isatty(fd) == 0 else {
        throw ScanError.input
    }
    let pipe = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    try await scan(URL(fileURLWithPath: CommandLine.arguments[1]), pipe)
    try pipe.close()
} catch {
    // Do not forward private paths, payloads, or AVFoundation/Vision diagnostics.
    exit(1)
}
