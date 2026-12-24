package cn.go2china.android.hk.me

import cn.go2china.android.R

// Build 105 LioMetroCity catalogue order. Only the bundled illustrations and bilingual names are used.
internal class Stamp(val id: String, val en: String, val zh: String, val art: Int, val cover: Int = art) {
    fun name(language: String) = if (language == "zh") zh else en
}

internal val stamps = orderStamps(listOf(
    Stamp("beijing", "Beijing", "北京", R.drawable.tf105e_stamp_beijing, R.drawable.tf105e_cover_beijing),
    Stamp("shanghai", "Shanghai", "上海", R.drawable.tf105e_stamp_shanghai, R.drawable.tf105e_cover_shanghai),
    Stamp("guangzhou", "Guangzhou", "广州", R.drawable.tf105e_stamp_guangzhou, R.drawable.tf105e_cover_guangzhou),
    Stamp("shenzhen", "Shenzhen", "深圳", R.drawable.tf105e_stamp_shenzhen),
    Stamp("chengdu", "Chengdu", "成都", R.drawable.tf105e_stamp_chengdu),
    Stamp("hangzhou", "Hangzhou", "杭州", R.drawable.tf105e_stamp_hangzhou),
    Stamp("xian", "Xi'an", "西安", R.drawable.tf105e_stamp_xian),
    Stamp("chongqing", "Chongqing", "重庆", R.drawable.tf105e_stamp_chongqing),
    Stamp("changchun", "Changchun", "长春", R.drawable.tf105e_stamp_changchun),
    Stamp("changsha", "Changsha", "长沙", R.drawable.tf105e_stamp_changsha),
    Stamp("changzhou", "Changzhou", "常州", R.drawable.tf105e_stamp_changzhou),
    Stamp("dalian", "Dalian", "大连", R.drawable.tf105e_stamp_dalian),
    Stamp("dongguan", "Dongguan", "东莞", R.drawable.tf105e_stamp_dongguan),
    Stamp("foshan", "Foshan", "佛山", R.drawable.tf105e_stamp_foshan),
    Stamp("fuzhou", "Fuzhou", "福州", R.drawable.tf105e_stamp_fuzhou),
    Stamp("guiyang", "Guiyang", "贵阳", R.drawable.tf105e_stamp_guiyang),
    Stamp("haerbin", "Harbin", "哈尔滨", R.drawable.tf105e_stamp_haerbin),
    Stamp("hefei", "Hefei", "合肥", R.drawable.tf105e_stamp_hefei),
    Stamp("huhehaote", "Hohhot", "呼和浩特", R.drawable.tf105e_stamp_huhehaote),
    Stamp("jinan", "Jinan", "济南", R.drawable.tf105e_stamp_jinan),
    Stamp("kunming", "Kunming", "昆明", R.drawable.tf105e_stamp_kunming),
    Stamp("lanzhou", "Lanzhou", "兰州", R.drawable.tf105e_stamp_lanzhou),
    Stamp("luoyang", "Luoyang", "洛阳", R.drawable.tf105e_stamp_luoyang),
    Stamp("nanchang", "Nanchang", "南昌", R.drawable.tf105e_stamp_nanchang),
    Stamp("nanjing", "Nanjing", "南京", R.drawable.tf105e_stamp_nanjing),
    Stamp("nanning", "Nanning", "南宁", R.drawable.tf105e_stamp_nanning),
    Stamp("nantong", "Nantong", "南通", R.drawable.tf105e_stamp_nantong),
    Stamp("ningbo", "Ningbo", "宁波", R.drawable.tf105e_stamp_ningbo),
    Stamp("qingdao", "Qingdao", "青岛", R.drawable.tf105e_stamp_qingdao),
    Stamp("shaoxing", "Shaoxing", "绍兴", R.drawable.tf105e_stamp_shaoxing),
    Stamp("shenyang", "Shenyang", "沈阳", R.drawable.tf105e_stamp_shenyang),
    Stamp("shijiazhuang", "Shijiazhuang", "石家庄", R.drawable.tf105e_stamp_shijiazhuang),
    Stamp("suzhou", "Suzhou", "苏州", R.drawable.tf105e_stamp_suzhou),
    Stamp("taiyuan", "Taiyuan", "太原", R.drawable.tf105e_stamp_taiyuan),
    Stamp("tianjin", "Tianjin", "天津", R.drawable.tf105e_stamp_tianjin),
    Stamp("wuhan", "Wuhan", "武汉", R.drawable.tf105e_stamp_wuhan),
    Stamp("wulumuqi", "Ürümqi", "乌鲁木齐", R.drawable.tf105e_stamp_wulumuqi),
    Stamp("wuxi", "Wuxi", "无锡", R.drawable.tf105e_stamp_wuxi),
    Stamp("xiamen", "Xiamen", "厦门", R.drawable.tf105e_stamp_xiamen),
    Stamp("xuzhou", "Xuzhou", "徐州", R.drawable.tf105e_stamp_xuzhou),
    Stamp("zhengzhou", "Zhengzhou", "郑州", R.drawable.tf105e_stamp_zhengzhou),
)) { it.id }
internal class Portrait(val art: Int, val en: String, val zh: String)
internal val portraits = mapOf(
    "panda" to Portrait(R.drawable.tf105e_avatar_panda, "Panda", "熊猫"),
    "monkey" to Portrait(R.drawable.tf105e_avatar_monkey, "Monkey", "猴子"),
    "koi" to Portrait(R.drawable.tf105e_avatar_koi, "Koi", "锦鲤"),
    "crane" to Portrait(R.drawable.tf105e_avatar_crane, "Crane", "仙鹤"),
    "lantern" to Portrait(R.drawable.tf105e_avatar_lantern, "Lantern", "灯笼"),
    "xiaolongbao" to Portrait(R.drawable.tf105e_avatar_xiaolongbao, "Soup dumplings", "小笼包"),
    "train" to Portrait(R.drawable.tf105e_avatar_train, "High-speed train", "高铁"),
    "teapot" to Portrait(R.drawable.tf105e_avatar_teapot, "Teapot", "茶壶"),
    "dragon" to Portrait(R.drawable.tf105e_avatar_dragon, "Dragon", "龙"),
    "rabbit" to Portrait(R.drawable.tf105e_avatar_rabbit, "Rabbit", "兔子"),
    "cat" to Portrait(R.drawable.tf105e_avatar_cat, "Cat", "猫"),
    "yak" to Portrait(R.drawable.tf105e_avatar_yak, "Yak", "牦牛"),
    "tiger" to Portrait(R.drawable.tf105e_avatar_tiger, "Tiger", "老虎"),
    "deer" to Portrait(R.drawable.tf105e_avatar_deer, "Deer", "鹿"),
    "camel" to Portrait(R.drawable.tf105e_avatar_camel, "Camel", "骆驼"),
    "swallow" to Portrait(R.drawable.tf105e_avatar_swallow, "Swallow", "燕子"),
)
