import Foundation

/// #2340: which full-body lion stands on a "Lio says" card. Read from the answer's own words on this phone, nothing is
/// sent; the preview lets the traveller pick another pose before sharing.
enum LioQuoteLion {
    /// Words that point at each pose. Chinese cues match anywhere in the text; English cues match a whole word or its
    /// plural, so "restaurants" counts for eating and "seat" or "barely" count for nothing.
    static let cues: [(pose: LioChatHomePose, zh: [String], en: [String])] = [
        (.eat,
         ["吃", "美食", "小吃", "餐厅", "早餐", "午餐", "晚餐", "晚饭", "火锅", "烤鸭", "面馆", "菜单", "口味", "咖啡", "茶馆"],
         ["eat", "eating", "food", "restaurant", "dish", "snack", "breakfast", "lunch", "dinner", "noodle", "dumpling",
          "hotpot", "cafe", "coffee", "menu"]),
        (.walk,
         ["步行", "走路", "怎么走", "地铁", "公交", "打车", "出租车", "换乘", "高铁", "火车", "机场", "路线", "骑车"],
         ["walk", "walking", "metro", "subway", "bus", "taxi", "transfer", "train", "airport", "route", "direction",
          "bike"]),
        (.photo,
         ["拍照", "照片", "打卡", "机位", "全景", "景点", "风景", "博物馆", "日出", "日落"],
         ["photo", "picture", "camera", "view", "scenic", "museum", "sight", "sunrise", "sunset", "landmark"]),
        (.night,
         ["夜", "晚上", "酒吧", "住", "酒店", "民宿"],
         ["night", "evening", "bar", "nightlife", "hotel", "hostel", "stay", "staying"])
    ]

    /// The pose with the most cues in the answer; a tie goes to the earlier pose in `cues` (eat, walk, photo, night),
    /// and an answer with no cue gets the wave.
    static func pose(for answer: String) -> LioChatHomePose {
        let lowered = answer.lowercased()
        let words = lowered.split { !$0.isLetter }.map(String.init)
        var best: (pose: LioChatHomePose, score: Int) = (.hello, 0)
        for cue in cues {
            let chinese = cue.zh.reduce(0) { $0 + lowered.components(separatedBy: $1).count - 1 }
            let english = words.reduce(0) { count, word in
                count + (cue.en.contains { word == $0 || word == $0 + "s" || word == $0 + "es" } ? 1 : 0)
            }
            if chinese + english > best.score { best = (cue.pose, chinese + english) }
        }
        return best.pose
    }
}

extension LioChatHomePose {
    /// The name under each pose in the card preview's picker.
    var cardName: LioTripText {
        switch self {
        case .hello: .init(en: "Wave", zh: "挥手")
        case .eat: .init(en: "Eat", zh: "吃")
        case .walk: .init(en: "Walk", zh: "走")
        case .photo: .init(en: "Photo", zh: "拍照")
        case .night: .init(en: "Night", zh: "夜游")
        }
    }
}

enum LioQuoteCardCopy {
    static let title = LioTripText(en: "Lio card", zh: "Lio 说卡片")
    static let pose = LioTripText(en: "Lion", zh: "醒狮")
    static let failed = LioTripText(en: "Couldn’t make this card", zh: "未能生成卡片")
}

#if os(iOS)
import SwiftUI

/// "Make a card" with the share lions on: the card, a row of poses to swap the lion, and one Share button.
struct LioQuoteCardSheet: View {
    let text: String
    let language: LioLanguage

    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var colorScheme
    @State private var pose: LioChatHomePose
    @State private var shared: LioSharedImage?
    @State private var failed = false

    init(text: String, language: LioLanguage, pose: LioChatHomePose? = nil) {
        self.text = text
        self.language = language
        _pose = State(initialValue: pose ?? LioQuoteLion.pose(for: text))
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: LioTheme.Spacing.md) {
                GeometryReader { proxy in
                    let size = LioQuoteCardView.pixels
                    let scale = min(proxy.size.width / size.width, proxy.size.height / size.height)
                    LioQuoteCardView(text: text, language: language, lion: pose)
                        .scaleEffect(scale, anchor: .topLeading)
                        .frame(width: size.width * scale, height: size.height * scale, alignment: .topLeading)
                        .clipShape(RoundedRectangle(cornerRadius: LioTheme.Radius.small))
                        .overlay(RoundedRectangle(cornerRadius: LioTheme.Radius.small).stroke(LioTheme.hairline))
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(LioQuoteCardCopy.title.text(language) + ", " + pose.cardName.text(language))
                        .accessibilityAddTraits(.isImage)
                        .accessibilityIdentifier("lio.answer.card-preview")
                }
                poses
                Button(action: share) {
                    Label(LioShareCopy.share.text(language), systemImage: "square.and.arrow.up")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(LioPrimaryButtonStyle())
                .accessibilityIdentifier("lio.answer.card-share")
            }
            .padding(LioTheme.Spacing.md)
            .background(LioTheme.paper)
            .navigationTitle(LioQuoteCardCopy.title.text(language))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button { dismiss() } label: { Text(language.text("Done", "完成")).frame(minHeight: 44) }
                        .accessibilityIdentifier("lio.answer.card-done")
                }
            }
        }
        .tint(LioTheme.vermilion)
        .sheet(item: $shared) { LioShareSheet($0).ignoresSafeArea() }
        .alert(LioQuoteCardCopy.failed.text(language), isPresented: $failed) {
            Button(language.text("OK", "好"), role: .cancel) {}
        }
    }

    private var poses: some View {
        HStack(spacing: LioTheme.Spacing.xs) {
            ForEach(LioChatHomePose.allCases, id: \.self) { option in
                Button { pose = option } label: {
                    VStack(spacing: 2) {
                        Group {
                            if let image = LioRedesignAssets.image(id: option.assetID) {
                                image.resizable().scaledToFit()
                            } else {
                                LioPortrait(size: LioTheme.QuoteLion.thumbnail * 0.6)
                            }
                        }
                        .frame(width: LioTheme.QuoteLion.thumbnail, height: LioTheme.QuoteLion.thumbnail)
                        Text(option.cardName.text(language))
                            .lioTypeface(.meta)
                            .foregroundStyle(option == pose ? LioTheme.vermilion : LioTheme.inkSecondary)
                    }
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .padding(.vertical, LioTheme.Spacing.xs)
                    .overlay {
                        RoundedRectangle(cornerRadius: LioTheme.Radius.small)
                            .stroke(option == pose ? LioTheme.vermilion : .clear, lineWidth: 2)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(LioQuoteCardCopy.pose.text(language) + ", " + option.cardName.text(language))
                .accessibilityAddTraits(option == pose ? .isSelected : [])
                .accessibilityIdentifier("lio.answer.card-pose." + option.cardName.en.lowercased())
            }
        }
    }

    private func share() {
        let card = LioQuoteCardView(text: text, language: language, lion: pose)
        guard let image = LioShareRenderer.render(card, pixels: LioQuoteCardView.pixels, colorScheme: colorScheme) else {
            failed = true
            return
        }
        shared = LioSharedImage(image)
    }
}

extension LioTheme {
    enum QuoteLion {
        static let thumbnail: CGFloat = 52
    }
}

extension LioTheme.Share {
    /// The full-body lion standing in the bottom-right corner of a "Lio says" card.
    static let quoteLion: CGFloat = 300
}

#if DEBUG
extension LioQuoteLion {
    /// `--lio-rd-gallery-quote-card <wave|eat|walk|photo|night|long>`: an answer that reads as that pose.
    static func gallerySample(_ name: String, language: LioLanguage) -> String {
        switch name {
        case "long":
            // Past the card's 280-character cut, to check the text still fits above the lion.
            String(repeating: gallerySample("walk", language: language) + " ", count: 10)
        case "eat":
            language.text("Start with a jianbing from a hutong stall, have zhajiang noodles for lunch and save dinner for roast duck.",
                          "早上先在胡同口吃一套煎饼果子，中午来一碗炸酱面，晚餐留给烤鸭。")
        case "walk":
            language.text("It’s a ten-minute walk to the metro. Take Line 2 to Qianmen and follow the orange signs to transfer.",
                          "步行十分钟到地铁站，坐 2 号线到前门，换乘时跟着橙色指示牌。")
        case "photo":
            language.text("Wanchun Pavilion on Jingshan is the best spot for a photo over the whole Forbidden City. Get there half an hour before sunset.",
                          "景山万春亭是拍故宫全景最好的机位，日落前半小时到，光线最柔。")
        case "night":
            language.text("In the evening, stroll round Houhai: the bar street is lively at night, and a taxi back to the hotel takes about ten minutes.",
                          "晚上去后海转转，夜里的酒吧街很热闹，回酒店打车十来分钟。")
        default:
            language.text("Nice to meet you! Tell me which city and how many days, and I’ll help you plan.",
                          "很高兴认识你！告诉我去哪座城市、玩几天，我来帮你排。")
        }
    }
}
#endif
#endif
