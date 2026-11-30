// Person matte for talking-head / webcam footage using Apple Vision (macOS 12+, on-device).
//
// Writes one 8-bit grey mask frame per video frame to stdout (raw gray, same
// size as the input), so ffmpeg can turn it into a matte video:
//
//   swiftc -O person_matte.swift -o person_matte
//   ./person_matte cam.mp4 | ffmpeg -f rawvideo -pix_fmt gray -s 1280x720 -r 30 -i - \
//       -vf "tmix=frames=3" -c:v libx264 -crf 8 -pix_fmt yuv420p matte.mp4
//
// cutout.py runs this for you (--backend vision). Quality level .accurate holds
// hair and hands well. Smooth flicker with tmix=3 and finish the edge (slight
// erode + feather) when compositing.
import AVFoundation
import CoreImage
import Foundation
import Vision

let args = CommandLine.arguments
guard args.count >= 2 else {
    FileHandle.standardError.write("usage: person_matte <video> > mask.gray\n".data(using: .utf8)!)
    exit(2)
}
let asset = AVAsset(url: URL(fileURLWithPath: args[1]))
guard let track = asset.tracks(withMediaType: .video).first else { exit(3) }
let reader = try AVAssetReader(asset: asset)
let output = AVAssetReaderTrackOutput(
    track: track,
    outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
reader.add(output)
reader.startReading()

let request = VNGeneratePersonSegmentationRequest()
request.qualityLevel = .accurate
request.outputPixelFormat = kCVPixelFormatType_OneComponent8
let context = CIContext(options: [.workingColorSpace: NSNull()])
let width = Int(track.naturalSize.width)
let height = Int(track.naturalSize.height)
var bitmap = [UInt8](repeating: 0, count: width * height)
var frames = 0
let out = FileHandle.standardOutput

while let sample = output.copyNextSampleBuffer() {
    guard let pixels = CMSampleBufferGetImageBuffer(sample) else { continue }
    let handler = VNImageRequestHandler(cvPixelBuffer: pixels, options: [:])
    try handler.perform([request])
    if let mask = request.results?.first?.pixelBuffer {
        let image = CIImage(cvPixelBuffer: mask)
        let scale = CGFloat(height) / image.extent.height
        let aspect = (CGFloat(width) / image.extent.width) / scale
        let filter = CIFilter(name: "CILanczosScaleTransform")!
        filter.setValue(image, forKey: kCIInputImageKey)
        filter.setValue(scale, forKey: kCIInputScaleKey)
        filter.setValue(aspect, forKey: kCIInputAspectRatioKey)
        let scaled = filter.outputImage!
        context.render(scaled, toBitmap: &bitmap, rowBytes: width,
                       bounds: CGRect(x: 0, y: 0, width: width, height: height),
                       format: .L8, colorSpace: nil)
    } else {
        for i in 0..<bitmap.count { bitmap[i] = 0 }
    }
    out.write(Data(bitmap))
    frames += 1
}
FileHandle.standardError.write("person_matte: \(frames) frames \(width)x\(height)\n".data(using: .utf8)!)
