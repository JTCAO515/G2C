import Foundation

/// The photo wall's 42 photos (SPEC §1): 36 from web/assets/sights plus 6 added for the wall, all CC BY, CC BY-SA
/// or CC0, each with a row in web/assets/sights/CREDITS.md (a host test checks both). The asset of `name` is
/// `SignInPhoto-<name>` in LioSignInPhotos.xcassets: 336 × 402 px, centre-cropped from the web file.
struct LioSignInAPhoto: Sendable, Equatable, Identifiable {
    let name: String
    let title: String
    let author: String
    let licence: String
    let licenceURL: String
    let source: String
    var id: String { name }
    var asset: String { "SignInPhoto-\(name)" }
}

enum LioSignInAPhotos {
    static let all: [LioSignInAPhoto] = [
        .init(name: "cantontower", title: "Canton Tower", author: "WabbitWanderer", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/44251652@N08/26523097109"),
        .init(name: "chongqing", title: "Chongqing At Night", author: "@yakobusan Jakob Montrasio", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/37803129@N00/430951782"),
        .init(name: "danxia", title: "DSC_5185", author: "lwtt93", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/37195641@N03/10756841104"),
        .init(name: "dimsum", title: "Chinatown dim sum", author: "jonapark", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/93493277@N02/8591339848"),
        .init(name: "fenghuang", title: "Ancient town of Fenghuang", author: "Unai Sarasola", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/54156278@N06/32710113078"),
        .init(name: "forbidden", title: "Forbidden city palace architecture", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/6041890/photo-image-public-domain-sky-free"),
        .init(name: "harbin", title: "Snow and Ice World festival in Harbin, China", author: "Rincewind42", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/65178094@N00/3238484982"),
        .init(name: "heaven", title: "3-tier pagoda", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/3305536/free-photo-image-china-beijing-wallpaper-pattern"),
        .init(name: "hongkong", title: "Hong Kong ~ at Christmas", author: "VasenkaPhotography", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/40774255@N07/5330122073"),
        .init(name: "hotpot", title: "麻辣火锅汤 Sichuan Hotpot", author: "avlxyz", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/10559879@N00/1648194463"),
        .init(name: "huangshan", title: "Fog rolling rugged mountain ridges", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/3290702/free-photo-image-chinese-landscape-chinese-aerial-view"),
        .init(name: "hutong", title: "DSC00410- Beijing Hutong", author: "lyng883", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/87616709@N00/4410657600"),
        .init(name: "jinshanling", title: "Jinshanling Great Wall", author: "cnneil", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/62510930@N07/15365625375"),
        .init(name: "jiuzhaigou", title: "Five Flower Lake, Jiuzhaigou Valley", author: "jmhullot", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/32856635@N00/18017153369"),
        .init(name: "kashgar", title: "20160513_China_6386 Kashgar sRGB", author: "Dan Lundberg", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/9508280@N07/29960352516"),
        .init(name: "lanterns", title: "Red Chinese lanterns", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/5917251/image-background-lights-public-domain"),
        .init(name: "leshan", title: "Leshan Giant Buddha", author: "mzcrazymz", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/125945909@N05/17116984521"),
        .init(name: "lijiang", title: "Lijiang Old Town - Black Dragon Pool", author: "Mulligan Stu", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/15492105@N06/8235079120"),
        .init(name: "liriver", title: "Li River, Guilin, China", author: "Omar A.", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/78327732@N00/2852132242"),
        .init(name: "longji", title: "Longji Rice Terraces at Jinkeng Dazhai", author: "Navjot Singh - British Journalist and Photographer", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/43564572@N04/14165434443"),
        .init(name: "longjing", title: "Tea Field at Hangzhou's LongJing Tea Village / 茶田在杭州的龙井村", author: "Vladimir K. Photography", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/98241408@N07/9294005226"),
        .init(name: "macau", title: "Senado Square - Macau", author: "andryn2006", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/84985982@N00/34908084593"),
        .init(name: "panda", title: "Untitled", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/5941647/free-public-domain-cc0-photo"),
        .init(name: "pingyao", title: "Pingyao Ancient City", author: "Kan W.", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/28246840@N07/4811910449"),
        .init(name: "potala", title: "Tibet monastery architecture, Potala palace", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/6017349/photo-image-public-domain-nature-free"),
        .init(name: "shanghai", title: "Free Shanghai skyline, China photo", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/5920559/photo-image-public-domain-water-free"),
        .init(name: "summerpalace", title: "Summer Palace, Beijing", author: "D-Stanley", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/79721788@N00/5062734521"),
        .init(name: "suzhou", title: "Suzhou / Garden of the Master of the Nets", author: "macchi", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/48899830@N00/12050260993"),
        .init(name: "terracotta", title: "Terracotta Army Emperor Qinshihuang's Mausoleum", author: "rawpixel", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://www.rawpixel.com/image/6040047/photo-image-public-domain-statue-free"),
        .init(name: "tigerleaping", title: "Tiger Leaping Gorge", author: "Mulligan Stu", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/15492105@N06/8241544856"),
        .init(name: "train", title: "G category high speed train, Beijing West Railway Station, China", author: "travelourplanet.com", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/63503049@N03/9739472905"),
        .init(name: "westlake", title: "west lake, hangzhou, china", author: "preetamrai", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/51035566865@N01/911658"),
        .init(name: "xianwall", title: "Xi'an City Wall", author: "D-Stanley", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://www.flickr.com/photos/79721788@N00/48696360238"),
        .init(name: "yangshuo", title: "Yangshuo", author: "Rod Waddington", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/64607715@N05/34002789078"),
        .init(name: "yugarden", title: "Yu Garden, Shanghai, China -豫园, 上海，中国", author: "Romain Pontida", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/105106606@N05/15940761020"),
        .init(name: "zhangjiajie", title: "Zhangjiajie Cable Car", author: "john0philip", licence: "CC BY-SA 2.0", licenceURL: "https://creativecommons.org/licenses/by-sa/2.0/", source: "https://www.flickr.com/photos/33286154@N00/532251080"),
        // Added for the photo wall (2026-12-08, Wikimedia Commons).
        .init(name: "bund", title: "The Bund, Shanghai, 2", author: "Nikolamikovic82", licence: "CC0 1.0 (public domain)", licenceURL: "https://creativecommons.org/publicdomain/zero/1.0/", source: "https://commons.wikimedia.org/wiki/File:The_Bund,_Shanghai,_2.jpg"),
        .init(name: "gulangyu", title: "Gulangyu", author: "Jakob Montrasio", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://commons.wikimedia.org/wiki/File:Gulangyu.jpg"),
        .init(name: "hani-terraces", title: "1 yuanyang rice terrace duoyishu sunrise 2012", author: "chensiyuan", licence: "CC BY-SA 4.0", licenceURL: "https://creativecommons.org/licenses/by-sa/4.0/", source: "https://commons.wikimedia.org/wiki/File:1_yuanyang_rice_terrace_duoyishu_sunrise_2012.jpg"),
        .init(name: "huangguoshu", title: "Huangguoshu Waterfall", author: "Dounai", licence: "CC BY-SA 3.0", licenceURL: "https://creativecommons.org/licenses/by-sa/3.0/", source: "https://commons.wikimedia.org/wiki/File:Huangguoshu_Waterfall.jpg"),
        .init(name: "mogao", title: "Mogao Caves", author: "xiquinhosilva", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://commons.wikimedia.org/wiki/File:Mogao_Caves_(54376969262).jpg"),
        .init(name: "peking-duck", title: "Peking Duck, 2014 (02)", author: "City Foodsters", licence: "CC BY 2.0", licenceURL: "https://creativecommons.org/licenses/by/2.0/", source: "https://commons.wikimedia.org/wiki/File:Peking_Duck,_2014_(02).jpg"),
    ]
}
