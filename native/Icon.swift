import AppKit
import CoreGraphics
import CoreText

let size = 1024
let space = CGColorSpace(name: CGColorSpace.sRGB)!
let canvas = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                       bytesPerRow: 0, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!

func color(_ rgb: UInt32, alpha: CGFloat = 1) -> CGColor {
    CGColor(red: CGFloat((rgb >> 16) & 255) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
            blue: CGFloat(rgb & 255) / 255, alpha: alpha)
}
func rounded(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ r: CGFloat) -> CGPath {
    CGPath(roundedRect: CGRect(x: x, y: y, width: w, height: h), cornerWidth: r, cornerHeight: r, transform: nil)
}
func fill(_ path: CGPath, _ color: CGColor) {
    canvas.addPath(path); canvas.setFillColor(color); canvas.fillPath()
}
func stroke(_ path: CGPath, _ color: CGColor, width: CGFloat) {
    canvas.addPath(path); canvas.setStrokeColor(color); canvas.setLineWidth(width)
    canvas.setLineCap(.round); canvas.setLineJoin(.round); canvas.strokePath()
}
func gradient(_ path: CGPath, from: CGPoint, to: CGPoint, colors: [CGColor]) {
    canvas.saveGState()
    canvas.addPath(path); canvas.clip()
    let stops = CGGradient(colorsSpace: space, colors: colors as CFArray, locations: nil)!
    canvas.drawLinearGradient(stops, start: from, end: to, options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
    canvas.restoreGState()
}
func line(_ points: [CGPoint]) -> CGPath {
    let path = CGMutablePath()
    path.addLines(between: points)
    return path
}

let tile = rounded(80, 88, 864, 864, 194)
canvas.saveGState()
canvas.setShadow(offset: CGSize(width: 0, height: -15), blur: 45, color: color(0x0B245B, alpha: 0.32))
fill(tile, color(0x173BAA))
canvas.restoreGState()
gradient(tile, from: CGPoint(x: 220, y: 925), to: CGPoint(x: 807, y: 145),
         colors: [color(0x4776FC), color(0x234BCA), color(0x102B89)])
stroke(rounded(84, 92, 856, 856, 190), color(0xFFFFFF, alpha: 0.20), width: 4)

let envelope = rounded(185, 369, 560, 380, 66)
canvas.saveGState()
canvas.setShadow(offset: CGSize(width: 0, height: -20), blur: 38, color: color(0x071F70, alpha: 0.45))
fill(envelope, color(0xF4F9FF))
canvas.restoreGState()
gradient(envelope, from: CGPoint(x: 460, y: 749), to: CGPoint(x: 460, y: 369),
         colors: [color(0xFFFFFF), color(0xE8F1FF)])

let flap = CGMutablePath()
flap.move(to: CGPoint(x: 215, y: 698))
flap.addLine(to: CGPoint(x: 425, y: 526))
flap.addQuadCurve(to: CGPoint(x: 500, y: 526), control: CGPoint(x: 463, y: 497))
flap.addLine(to: CGPoint(x: 714, y: 698))
stroke(flap, color(0x3D66D1), width: 21)
stroke(line([CGPoint(x: 219, y: 408), CGPoint(x: 375, y: 539)]), color(0x92A9E8), width: 14)
stroke(line([CGPoint(x: 711, y: 408), CGPoint(x: 550, y: 539)]), color(0x92A9E8), width: 14)

let document = CGMutablePath()
document.move(to: CGPoint(x: 548, y: 651))
document.addQuadCurve(to: CGPoint(x: 508, y: 611), control: CGPoint(x: 508, y: 651))
document.addLine(to: CGPoint(x: 508, y: 285))
document.addQuadCurve(to: CGPoint(x: 548, y: 245), control: CGPoint(x: 508, y: 245))
document.addLine(to: CGPoint(x: 807, y: 245))
document.addQuadCurve(to: CGPoint(x: 847, y: 285), control: CGPoint(x: 847, y: 245))
document.addLine(to: CGPoint(x: 847, y: 545))
document.addLine(to: CGPoint(x: 741, y: 651))
document.closeSubpath()

canvas.saveGState()
canvas.setShadow(offset: CGSize(width: -6, height: -16), blur: 31, color: color(0x061844, alpha: 0.52))
fill(document, color(0xC0FAEE))
canvas.restoreGState()
gradient(document, from: CGPoint(x: 532, y: 642), to: CGPoint(x: 824, y: 270),
         colors: [color(0xECFFF9), color(0xABF1DD), color(0x70DDC2)])
stroke(document, color(0xE8FFF7, alpha: 0.9), width: 5)

let fold = CGMutablePath()
fold.move(to: CGPoint(x: 741, y: 651))
fold.addLine(to: CGPoint(x: 741, y: 573))
fold.addQuadCurve(to: CGPoint(x: 772, y: 545), control: CGPoint(x: 741, y: 545))
fold.addLine(to: CGPoint(x: 847, y: 545))
fold.closeSubpath()
gradient(fold, from: CGPoint(x: 744, y: 560), to: CGPoint(x: 791, y: 618),
         colors: [color(0x49B9AE), color(0x8BE8D2)])

stroke(line([CGPoint(x: 556, y: 525), CGPoint(x: 681, y: 525)]), color(0x268D8A, alpha: 0.69), width: 13)
stroke(line([CGPoint(x: 556, y: 487), CGPoint(x: 755, y: 487)]), color(0x268D8A, alpha: 0.5), width: 13)

let label = rounded(534, 273, 287, 162, 30)
gradient(label, from: CGPoint(x: 550, y: 426), to: CGPoint(x: 815, y: 278),
         colors: [color(0x17484D), color(0x103443)])
let font = CTFontCreateWithName("HelveticaNeue-Bold" as CFString, 112, nil)
let text = NSAttributedString(string: "PST", attributes: [
    NSAttributedString.Key(kCTFontAttributeName as String): font,
    NSAttributedString.Key(kCTForegroundColorAttributeName as String): color(0xF5FFFC),
])
let glyphs = CTLineCreateWithAttributedString(text)
let bounds = CTLineGetBoundsWithOptions(glyphs, .useGlyphPathBounds)
canvas.textPosition = CGPoint(x: 677.5 - bounds.midX, y: 354 - bounds.midY)
CTLineDraw(glyphs, canvas)

let bitmap = NSBitmapImageRep(cgImage: canvas.makeImage()!)
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
