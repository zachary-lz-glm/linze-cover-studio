// Read-only candidate locator. No face embeddings, identification, image files or library access.
import Foundation
import AVFoundation
import Vision
import ImageIO
import CoreVideo

struct Candidate: Encodable {
    let time: Double
    let rect: [Double]
    let quality: Double?
    let tilt: Double?
    let shoulders: [[Double]]?
}
enum ProbeError: Error { case badInput, cannotDecode }

func locate() throws {
    let args = Array(CommandLine.arguments.dropFirst())
    let nums = args.dropFirst().compactMap { Double($0) }
    guard let path = args.first, nums.count == 7 else { throw ProbeError.badInput }
    let (start, end, step) = (nums[0], nums[1], nums[2])
    guard step >= 0.04, end > start, start >= 0 else { throw ProbeError.badInput }
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let track = asset.tracks(withMediaType: .video).first else { throw ProbeError.cannotDecode }
    let m = track.preferredTransform
    let orientation: CGImagePropertyOrientation
    if m.b > 0.5 { orientation = .right }
    else if m.b < -0.5 { orientation = .left }
    else if m.a < -0.5 { orientation = .down }
    else { orientation = .up }
    let reader = try AVAssetReader(asset: asset)
    let origin = CMTimeGetSeconds(track.timeRange.start)
    let zero = origin.isFinite ? origin : 0
    reader.timeRange = CMTimeRange(start: CMTime(seconds: zero+start, preferredTimescale: 60000),
                                   duration: CMTime(seconds: end-start, preferredTimescale: 60000))
    let out = AVAssetReaderTrackOutput(track: track, outputSettings: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange])
    out.alwaysCopiesSampleData = false
    guard reader.canAdd(out) else { throw ProbeError.cannotDecode }
    reader.add(out)
    guard reader.startReading() else { throw ProbeError.cannotDecode }
    var next = start
    var results = [Candidate]()
    while let sample = out.copyNextSampleBuffer() {
        let time = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sample))-zero
        if time < next-0.00001 || time >= end { continue }
        repeat { next += step } while next <= time
        try autoreleasepool {
            guard let frame = CMSampleBufferGetImageBuffer(sample) else { return }
            let handler = VNImageRequestHandler(cvPixelBuffer:frame, orientation:orientation)
            let quality = VNDetectFaceCaptureQualityRequest()
            let pose = VNDetectHumanBodyPoseRequest()
            try handler.perform([quality,pose])
            var bodies = [(CGPoint, [[Double]])]()
            for body in pose.results ?? [] {
                guard let pts = try? body.recognizedPoints(.all),
                      let head = pts[.nose], let l = pts[.leftShoulder], let r = pts[.rightShoulder],
                      min(head.confidence,l.confidence,r.confidence) > 0.34 else { continue }
                bodies.append((head.location, [l,r].map { [Double($0.location.x),Double(1-$0.location.y)] }))
            }
            for face in quality.results ?? [] {
                let b = face.boundingBox
                guard b.midX >= nums[3], b.midX <= nums[5], 1-b.midY >= nums[4], 1-b.midY <= nums[6] else { continue }
                let pairs = bodies.filter { b.insetBy(dx:-b.width*0.5,dy:-b.height*0.5).contains($0.0) }
                let rect = [Double(b.minX),Double(1-b.maxY),Double(b.maxX),Double(1-b.minY)]
                results.append(Candidate(time:time,rect:rect,quality:face.faceCaptureQuality.map { Double($0) },
                    tilt:face.roll.map { $0.doubleValue * 180 / .pi },
                    shoulders:pairs.count == 1 ? pairs[0].1 : nil))
            }
        }
    }
    guard reader.status == .completed else { throw reader.error ?? ProbeError.cannotDecode }
    FileHandle.standardOutput.write(try JSONEncoder().encode(results))
}
do { try locate() } catch {
    FileHandle.standardError.write(Data("无法分析此素材或平台不支持 Vision。改用 sheets 或 peek。\n".utf8))
    exit(2)
}
