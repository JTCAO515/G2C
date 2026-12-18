import SwiftUI

private let sea = Color(red: 0.038, green: 0.246, blue: 0.26)
private let coral = Color(red: 0.79, green: 0.23, blue: 0.105)
private let paper = Color(red: 1, green: 0.968, blue: 0.896)

enum PostcardMessage: CaseIterable {
    case arrival, stroll, reunion
    func lines(_ lang: LioLanguage) -> (String, String) {
        switch self {
        case .arrival:
            (lang.text("Meet me in China.", "来中国找我吧。"),
             lang.text("I know a little place for breakfast.", "我知道一家好吃的早点铺。"))
        case .stroll:
            (lang.text("Bring comfy shoes.", "穿双舒服的鞋。"),
             lang.text("Let’s get lost in the old streets.", "一起去老街逛到天黑吧。"))
        case .reunion:
            (lang.text("It’s been too long.", "好久不见。"),
             lang.text("Tea’s on me when you get here.", "等你到了，我请你喝茶。"))
        }
    }
}

struct LioPostcard: View {
    private static let shadowBlur: CGFloat = 5
    let language: LioLanguage
    let stamp: CGImage
    let message: PostcardMessage
    let signedBy: String?
    let code: String
    let qr: CGImage
    let destination: PostcardDestination

    var body: some View {
        HStack(spacing: 0) {
            letter.frame(width: 788)
            Rectangle().fill(sea.opacity(0.32)).frame(width: 1, height: 506)
            VStack(spacing: 0) {
                Image(decorative: stamp, scale: 1).rotationEffect(.degrees(4)).shadow(color: sea.opacity(0.15), radius: Self.shadowBlur, y: 3)
                    .padding(.bottom, 47)
                let side = CGFloat(qr.width * (162 / qr.width))
                Image(decorative: qr, scale: 1).interpolation(.none).resizable()
                    .frame(width: side, height: side)
                    .frame(width: 210, height: 210).background(.white)
                Text(destination.label(language))
                    .font(.system(size: 19, weight: .medium)).padding(.top, 11)
                Text(verbatim: destination.display).font(.system(size: 21, weight: .bold))
            }
            .frame(width: 411)
        }
        .frame(width: 1200, height: 630)
        .background(paper)
        .foregroundStyle(sea)
        .overlay(alignment: .top) { stripe }
        .overlay(alignment: .bottom) { stripe }
    }

    private var stripe: some View {
        Canvas { context, _ in
            for i in 0..<20 {
                var path = Path()
                path.move(to: CGPoint(x: 60*i, y: 20))
                path.addLine(to: CGPoint(x: 60*i+30, y: -10))
                context.stroke(path, with: .color(i.isMultiple(of: 2) ? sea : coral), lineWidth: 17)
            }
        }.frame(height: 10).clipped()
    }

    private var letter: some View {
        let copy = message.lines(language)
        return VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Go2China").font(.system(size: 32, weight: .bold, design: .serif))
                Spacer()
                Text("POSTCARD   /   明信片").tracking(3)
                    .font(.system(size: 19, weight: .bold)).foregroundStyle(coral)
            }
            Rectangle().fill(sea).frame(height: 2).padding(.top, 17)
            Spacer()
            Text(verbatim: copy.0).font(.system(size: 69, weight: .bold, design: .serif))
                .lineLimit(1).minimumScaleFactor(0.76)
            Text(verbatim: copy.1).font(.system(size: 35, design: .serif))
                .lineLimit(1).minimumScaleFactor(0.8).padding(.top, 13)
            Color.clear.frame(height: 52)
                .overlay(alignment: .leading) {
                    if let signedBy {
                        Self.signature(signedBy)
                            .foregroundStyle(coral).lineLimit(1).minimumScaleFactor(0.55)
                    }
                }
                .padding(.top, 24)
            Spacer()
            Rectangle().fill(sea.opacity(0.35)).frame(height: 1)
            Text(language.text("INVITATION CODE", "邀请码")).tracking(2)
                .font(.system(size: 19, weight: .semibold)).padding(.top, 20)
            Self.invite(code)
                .lineLimit(1).minimumScaleFactor(0.5)
                .frame(maxWidth: .infinity, minHeight: 78, alignment: .leading)
        }
        .padding(.horizontal, 62).frame(height: 498)
    }

    static func signature(_ name: String) -> Text {
        Text(verbatim: "— " + name).font(.system(size: 37, design: .serif)).italic()
    }

    static func invite(_ code: String) -> Text {
        Text(verbatim: code).font(.system(size: 32, weight: .semibold, design: .monospaced))
    }
}
