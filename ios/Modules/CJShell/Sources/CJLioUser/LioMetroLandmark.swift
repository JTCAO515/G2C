import SwiftUI

extension LioMetroCity {
    func cardLabel(_ language: LioLanguage) -> String {
        language.text(nameEN + ", " + nameZH, nameZH + "，" + nameEN)
    }
}

/// Original pen drawings on a 120 × 60 artboard. The catalogue still owns city availability.
struct LioMetroLandmark: View {
    let drawing: Path

    var body: some View {
        Canvas { context, size in
            let scale = min(size.width / 120, size.height / 60)
            context.translateBy(x: (size.width - 120 * scale) / 2, y: size.height - 60 * scale)
            context.scaleBy(x: scale, y: scale)
            context.fill(
                Path(ellipseIn: CGRect(x: 82, y: 7, width: 22, height: 22)),
                with: .color(LioTheme.vermilion.opacity(0.28)))
            var hills = Path()
            hills.move(to: CGPoint(x: 1, y: 51))
            hills.addCurve(to: CGPoint(x: 63, y: 47), control1: CGPoint(x: 32, y: 12), control2: CGPoint(x: 34, y: 49))
            hills.addQuadCurve(to: CGPoint(x: 119, y: 51), control: CGPoint(x: 97, y: 20))
            hills.closeSubpath()
            context.fill(hills, with: .color(LioTheme.jade.opacity(0.12)))
            context.stroke(
                drawing, with: .color(LioTheme.ink),
                style: StrokeStyle(lineWidth: 1.65, lineCap: .round, lineJoin: .round))
        }
    }

    nonisolated static func drawing(for id: String) -> Path? {
        var path = Path()
        func line(_ x: CGFloat, _ y: CGFloat, _ points: (CGFloat, CGFloat)...) {
            path.move(to: CGPoint(x: x, y: y))
            for point in points { path.addLine(to: CGPoint(x: point.0, y: point.1)) }
        }
        func arch(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ rise: CGFloat) {
            path.move(to: CGPoint(x: x, y: y))
            path.addQuadCurve(to: CGPoint(x: x + width, y: y), control: CGPoint(x: x + width / 2, y: y - rise * 2))
        }
        func oval(_ x: CGFloat, _ y: CGFloat, _ rx: CGFloat, _ ry: CGFloat) {
            path.addEllipse(in: CGRect(x: x - rx, y: y - ry, width: 2 * rx, height: 2 * ry))
        }
        func box(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) {
            path.addRect(CGRect(x: x, y: y, width: w, height: h))
        }
        func roof(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat, _ h: CGFloat) {
            line(x - r, y - 2, (x - r + 4, y), (x + r - 4, y), (x + r, y - 2))
            line(x - r + 4, y, (x - r / 2, y - h * 0.6), (x, y - h), (x + r / 2, y - h * 0.6), (x + r - 4, y))
        }
        func pagoda(_ x: CGFloat, _ base: CGFloat, _ count: Int, _ radius: CGFloat, _ step: CGFloat) {
            for i in 0..<count {
                let y = base - CGFloat(i + 1) * step
                let r = radius * (1 - 0.48 * CGFloat(i) / CGFloat(count))
                box(x - r / 2, y, r, step)
                roof(x, y, r, step * 0.68)
            }
            line(x, base - CGFloat(count) * step - step * 0.68, (x, base - CGFloat(count) * step - step * 0.68 - 4))
        }
        switch id {
        case "beijing":  // 祈年殿
            line(26, 51, (29, 47), (34, 47), (36, 43), (84, 43), (86, 47), (91, 47), (94, 51))
            box(42, 34, 36, 9)
            for x: CGFloat in [48, 54, 60, 66, 72] { line(x, 34, (x, 43)) }
            for i in 0..<3 {
                let y = CGFloat(34 - 8 * i)
                let r = CGFloat(28 - 4 * i)
                arch(60 - r, y, 2 * r, 8)
                line(60 - r, y, (60 + r, y))
            }
            oval(60, 7, 2, 2)
        case "shanghai":  // 东方明珠
            line(60, 2, (60, 15))
            oval(60, 19, 5, 5)
            oval(60, 39, 9, 9)
            for x: CGFloat in [57, 60, 63] { line(x, 24, (x, 30)) }
            line(42, 51, (52, 42))
            line(78, 51, (68, 42))
            line(51, 39, (69, 39))
            box(29, 37, 7, 14)
            box(84, 28, 7, 23)
            box(91, 41, 6, 10)
        case "guangzhou":  // 广州塔
            line(49, 51, (55, 34), (56, 24), (52, 12), (68, 12), (64, 24), (65, 34), (71, 51))
            line(52, 12, (67, 43), (52, 43), (68, 12))
            line(60, 12, (60, 2))
            for y: CGFloat in [16, 21, 26, 31, 36] { line(55, y, (65, y)) }
        case "shenzhen":  // 平安金融中心
            line(48, 51, (50, 21), (60, 3), (70, 21), (72, 51))
            line(54, 51, (55, 22), (60, 3), (65, 22), (66, 51))
            line(60, 11, (60, 51))
            box(31, 36, 10, 15)
            box(78, 29, 8, 22)
            box(86, 41, 10, 10)
        case "chengdu":  // 安顺廊桥
            box(16, 31, 88, 8)
            box(19, 23, 82, 8)
            roof(60, 23, 26, 10)
            roof(60, 16, 17, 8)
            for x: CGFloat in [28, 48, 60, 72, 92] { line(x, 24, (x, 31)) }
            for x: CGFloat in [16, 46, 76] { arch(x, 51, 28, 11) }
            line(12, 23, (108, 23))
        case "hangzhou":  // 三潭印月
            for x: CGFloat in [28, 60, 92] {
                oval(x, 41, 9, 7)
                oval(x, 40, 2, 2)
                line(x - 6, 34, (x + 6, 34), (x, 28), (x - 6, 34))
                oval(x, 25, 2, 3)
                line(x - 11, 48, (x + 11, 48))
            }
            arch(7, 23, 42, 6)
            line(12, 18, (43, 14))
        case "xian":  // 大雁塔
            for i in 0..<7 {
                let x = CGFloat(43 + i * 2)
                let y = CGFloat(51 - i * 6)
                line(x, y, (x + 1, y - 6), (119 - x, y - 6), (120 - x, y))
                line(x - 1, y - 6, (121 - x, y - 6))
                line(60, y - 2, (60, y - 4))
            }
            line(60, 9, (60, 4))
        case "chongqing":  // 解放碑
            box(43, 46, 34, 5)
            box(48, 40, 24, 6)
            box(52, 21, 16, 19)
            box(50, 9, 20, 12)
            oval(60, 15, 4, 4)
            line(60, 12, (60, 15), (63, 15))
            line(54, 9, (56, 5), (64, 5), (66, 9))
            for x: CGFloat in [56, 64] { line(x, 24, (x, 38)) }
        case "changchun":  // 长影旧址
            box(17, 29, 86, 22)
            box(36, 22, 48, 29)
            line(33, 22, (60, 11), (87, 22))
            for x: CGFloat in [41, 49, 57, 65, 73] { box(x, 28, 5, 23) }
            box(22, 34, 8, 9)
            box(90, 34, 8, 9)
        case "changsha":  // 杜甫江阁
            box(24, 42, 72, 9)
            box(37, 31, 46, 11)
            roof(60, 31, 36, 10)
            box(43, 19, 34, 7)
            roof(60, 19, 29, 11)
            line(48, 10, (72, 10))
            for x: CGFloat in [46, 55, 65, 74] { line(x, 32, (x, 41)) }
        case "changzhou":  // 天宁宝塔
            pagoda(60, 51, 7, 20, 5.7)
            box(36, 48, 48, 3)
        case "dalian":  // 星海湾大桥
            for x: CGFloat in [31, 81] {
                box(x, 13, 8, 38)
                box(x + 2, 17, 4, 12)
            }
            arch(35, 13, 50, -17)
            line(8, 38, (112, 38))
            line(8, 42, (112, 42))
            line(8, 35, (31, 13))
            line(89, 13, (112, 35))
            for x: CGFloat in [45, 55, 65, 75] { line(x, 30 - 0.026 * (x - 60) * (x - 60), (x, 38)) }
        case "dongguan":  // 虎门大桥
            box(39, 9, 12, 42)
            box(42, 15, 6, 13)
            line(7, 36, (112, 36))
            line(7, 39, (112, 39))
            box(98, 9, 8, 42)
            box(100, 14, 4, 15)
            arch(51, 9, 47, -20)
            line(40, 10, (9, 34))
            line(36, 47, (54, 47))
            for x: CGFloat in [56, 65, 75, 84, 93] { line(x, 29 - 0.036 * (x - 75) * (x - 75), (x, 36)) }
        case "foshan":  // 世纪莲
            oval(60, 35, 46, 13)
            for x: CGFloat in [22, 38, 54, 70, 86] { line(x, 28, (x + 7, 16), (x + 12, 29), (x + 5, 43), (x, 28)) }
        case "fuzhou":  // 白塔
            pagoda(60, 51, 7, 13, 5.5)
            roof(28, 42, 15, 7)
            box(21, 42, 14, 9)
        case "guiyang":  // 甲秀楼
            pagoda(60, 39, 3, 23, 8)
            box(29, 39, 62, 3)
            for x: CGFloat in [12, 35, 58, 81] { arch(x, 51, 22, 9) }
        case "haerbin":  // 圣索菲亚教堂
            box(36, 36, 48, 15)
            box(49, 25, 22, 11)
            arch(49, 25, 22, 16)
            line(49, 25, (71, 25))
            line(60, 9, (60, 3))
            line(57, 5, (63, 5))
            for x: CGFloat in [39, 81] {
                arch(x - 7, 36, 14, 10)
                line(x, 26, (x, 22))
            }
            arch(53, 51, 14, 14)
            oval(60, 31, 3, 3)
        case "hefei":  // 清风阁
            pagoda(60, 45, 4, 24, 8)
            box(31, 45, 58, 6)
            line(20, 51, (29, 41), (39, 41))
        case "huhehaote":  // 五塔寺
            box(24, 33, 72, 18)
            box(20, 29, 80, 4)
            for x: CGFloat in [32, 46, 60, 74, 88] { pagoda(x, 29, x == 60 ? 4 : 2, 7, 4) }
            arch(54, 51, 12, 13)
        case "jinan":  // 趵突泉
            for x: CGFloat in [37, 60, 83] {
                arch(x - 9, 44, 18, x == 60 ? 30 : 22)
                arch(x - 4, 44, 8, 15)
                oval(x, 45, 14, 3)
                line(x - 12, 31, (x - 15, 27))
                line(x + 12, 31, (x + 15, 27))
            }
        case "kunming":  // 金马碧鸡坊
            for x: CGFloat in [35, 85] {
                roof(x, 23, 21, 9)
                box(x - 12, 23, 24, 7)
                roof(x, 34, 26, 6)
                for dx: CGFloat in [-20, -11, 11, 20] { line(x + dx, 34, (x + dx, 51)) }
            }
        case "lanzhou":  // 中山桥
            for x: CGFloat in [10, 30, 50, 70, 90] {
                arch(x, 35, 20, 13)
                line(x, 35, (x + 5, 26), (x + 10, 35), (x + 15, 26), (x + 20, 35))
                box(x, 35, 20, 4)
                line(x, 39, (x, 51))
            }
        case "luoyang":  // 应天门
            box(14, 34, 92, 17)
            box(43, 23, 34, 11)
            roof(60, 23, 26, 9)
            roof(60, 16, 20, 7)
            for x: CGFloat in [23, 97] {
                box(x - 7, 25, 14, 9)
                roof(x, 25, 14, 8)
            }
            for x: CGFloat in [42, 55, 68] { arch(x, 51, 10, 12) }
        case "nanchang":  // 滕王阁
            pagoda(60, 42, 3, 30, 10)
            box(26, 42, 68, 9)
            for x: CGFloat in [23, 97] {
                roof(x, 38, 14, 7)
                box(x - 6, 38, 12, 4)
            }
            line(49, 51, (53, 42), (67, 42), (71, 51))
        case "nanjing":  // 中山陵祭堂
            roof(60, 21, 36, 12)
            box(32, 21, 56, 16)
            for x: CGFloat in [39, 54, 69] { arch(x, 37, 12, 13) }
            for i in 0..<4 {
                let d = CGFloat(i * 4)
                line(30 - d, 39 + d, (90 + d, 39 + d))
            }
        case "nanning":  // 国际会展中心
            box(14, 39, 92, 12)
            for x: CGFloat in [25, 42, 60, 78, 95] {
                let y: CGFloat = x == 60 ? 6 : (x == 25 || x == 95 ? 25 : 13)
                line(60, 39, (x - 7, y + 8), (x, y), (x + 7, y + 8), (60, 39))
            }
        case "nantong":  // 南通电视塔
            line(43, 51, (55, 31), (58, 14), (60, 3), (62, 14), (65, 31), (77, 51))
            oval(60, 23, 14, 4)
            oval(60, 29, 10, 2)
            line(51, 51, (60, 36), (69, 51))
        case "ningbo":  // 天一阁宝书楼
            box(21, 22, 78, 29)
            line(12, 22, (25, 13), (95, 13), (108, 22), (12, 22))
            line(16, 35, (104, 35))
            box(54, 38, 12, 13)
            for x: CGFloat in [25, 38, 51, 64, 77, 90] { box(x, 25, 6, 7) }
        case "qingdao":  // 五月的风
            for i in 0..<7 {
                let y = CGFloat(45 - i * 5)
                let r = CGFloat(8 + i * 3)
                line(60 - r, y, (60 + r, y - 8), (64 + r, y - 12))
            }
            line(52, 51, (52, 45))
            line(68, 51, (68, 41))
        case "shaoxing":  // 八字桥
            line(8, 51, (40, 24), (80, 24), (112, 51))
            line(19, 51, (41, 32), (79, 32), (101, 51))
            box(40, 32, 9, 19)
            box(71, 32, 9, 19)
            for i in 0..<5 {
                let d = CGFloat(i * 5)
                line(13 + d, 48 - d, (22 + d, 48 - d))
                line(107 - d, 48 - d, (98 - d, 48 - d))
            }
        case "shenyang":  // 沈阳故宫大政殿
            roof(60, 34, 38, 15)
            roof(60, 23, 32, 15)
            oval(60, 6, 2, 2)
            for x: CGFloat in [32, 44, 54, 66, 76, 88] { line(x, 34, (x, 48)) }
            box(24, 48, 72, 3)
            line(60, 8, (44, 23))
            line(60, 8, (76, 23))
        case "shijiazhuang":  // 赵州桥
            arch(7, 49, 106, 28)
            arch(24, 51, 72, 22)
            for x: CGFloat in [14, 27, 80, 93] { arch(x, x == 14 || x == 93 ? 45 : 37, 13, 8) }
            arch(7, 44, 106, 28)
        case "suzhou":  // 东方之门
            line(33, 51, (33, 17), (42, 7), (56, 5), (64, 5), (78, 7), (87, 17), (87, 51))
            arch(46, 51, 28, 36)
            arch(42, 51, 36, 40)
            for x: CGFloat in [38, 82] { line(x, 19, (x, 51)) }
        case "taiyuan":  // 双塔寺
            for x: CGFloat in [39, 81] { pagoda(x, 51, 9, 13, 4.6) }
        case "tianjin":  // 天津之眼
            oval(60, 26, 22, 22)
            oval(60, 26, 18, 18)
            for i in 0..<12 {
                let a = CGFloat(i) * .pi / 6
                line(60, 26, (60 + 18 * cos(a), 26 + 18 * sin(a)))
                oval(60 + 22 * cos(a), 26 + 22 * sin(a), 1.4, 1.4)
            }
            line(39, 51, (60, 26), (81, 51))
            line(11, 48, (109, 48))
        case "wuhan":  // 黄鹤楼
            pagoda(60, 47, 5, 29, 7)
            box(25, 47, 70, 4)
            for x: CGFloat in [44, 76] { line(x, 40, (x, 47)) }
        case "wulumuqi":  // 国际大巴扎观光塔
            line(49, 51, (54, 18), (66, 18), (71, 51))
            box(51, 13, 18, 5)
            arch(54, 13, 12, 8)
            for y: CGFloat in [24, 31, 38, 45] { line(54, y, (66, y)) }
            arch(19, 43, 27, 19)
            box(19, 43, 27, 8)
        case "wuxi":  // 灵山大佛
            oval(60, 13, 7, 9)
            arch(54, 10, 12, 4)
            line(53, 21, (44, 24), (40, 36), (46, 40), (46, 46), (74, 46), (78, 36), (74, 25), (67, 21))
            line(49, 24, (60, 36), (71, 24))
            line(42, 32, (38, 20), (43, 18), (48, 32))
            line(52, 41, (68, 33))
            box(38, 46, 44, 5)
        case "xiamen":  // 世茂双子塔
            for x: CGFloat in [29, 62] {
                line(x, 51, (x + 7, 22), (x + 26, 6), (x + 26, 51))
                line(x + 6, 51, (x + 12, 26), (x + 26, 6))
                line(x + 13, 51, (x + 26, 6))
            }
        case "xuzhou":  // 云龙山观景台
            line(10, 51, (28, 39), (43, 36), (77, 36), (93, 42), (110, 51))
            box(35, 30, 50, 6)
            roof(60, 23, 23, 11)
            box(47, 23, 26, 7)
            for x: CGFloat in [38, 49, 60, 71, 82] { line(x, 30, (x, 26)) }
            line(38, 51, (56, 36), (64, 36), (82, 51))
            line(45, 46, (75, 46))
            line(51, 41, (69, 41))
        case "zhengzhou":  // 二七纪念塔
            for x: CGFloat in [50, 70] {
                box(x - 9, 17, 18, 34)
                roof(x, 17, 15, 9)
                oval(x, 23, 4, 4)
                for y: CGFloat in [30, 35, 40, 45] { line(x - 10, y, (x + 10, y)) }
            }
            line(60, 13, (60, 3))
        default: return nil
        }
        line(6, 51, (114, 51))
        line(24, 55, (47, 55))
        line(67, 55, (96, 55))
        return path
    }
}
