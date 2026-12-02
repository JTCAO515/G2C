"""Offline check of the memory extraction gate's cue detector (CJ_LIO_MEMORY_EXTRACT_GATE). No model, no service, ¥0.

Two labelled lists of traveler messages:

  PREFERENCE     must never be gated (a gated preference is lost): the hard gate is `preference_gated == 0`
  NO_PREFERENCE  plain questions that may be gated; the gated share is the latency saved (reported, no threshold)

PREFERENCE reuses the statements of the repository's own preference fixtures (lio_memory_preferences, sensitive-word,
prompt, projection and title tests) plus zh / en / mixed forms, preferences inside questions and bare forms.

Usage:
  python -m eval.lio_memory_gate_eval
"""
import json
import sys

from cj_api.lio_memory_gate import has_preference_cue

PREFERENCE = (
    # embedded inside a question
    '我不吃辣，成都有什么好吃的？', "I'm vegetarian, what can I eat in Beijing?", '我们带着孩子，上海哪里好玩？',
    'We have a toddler, is the Great Wall OK?', '我对花生过敏，点菜时怎么说？', 'I am allergic to shellfish, how do I say that in Chinese?',
    '我不喜欢人多的地方，西安去哪里好？', "We don't want a packed schedule, what should we see in Hangzhou?",
    '我喜欢慢节奏的旅行，三天怎么排？', 'I prefer slow trips, plan 3 days in Beijing',
    '我晕车，从北京去承德坐什么好？', '我是穆斯林，北京哪里有清真餐厅？',
    # bare forms without a first-person verb
    "I'm vegetarian", 'no spicy please', 'vegan', '素食', '不要辣', 'wheelchair access?', 'travelling with kids',
    'budget trip', 'halal food only', 'gluten free options?', '微辣', '带老人出行', 'quiet hotels', '民宿', '靠窗的座位',
    'museums', 'boutique hotels', '博物馆和历史', 'slow pace', 'luxury travel', '经济型酒店',
    # pace / lodging / transport
    'I prefer a relaxed pace.', 'I now prefer a packed pace', '我喜欢轻松', '每天最多两个景点', 'I prefer no more than two sights a day',
    'I usually prefer window seats', '我不坐红眼航班', 'I always prefer a quiet entrance.', '我们是早起的人，行程可以早点开始',
    'We are night owls and like to sleep in', '我住酒店喜欢高楼层', 'I prefer staying in central hotels.', '我通常喜欢住精品酒店。',
    'I usually budget 500 yuan per day when I travel.', 'I prefer a budget of around 400 yuan per day.', '我们预算有限，越便宜越好',
    # allergies, diet, dislikes
    'I am allergic to peanuts and I prefer quiet places', '我不吃猪肉', 'I never eat beef, I like museums', '我不喝酒',
    "I can't handle spicy food", '我们家不吃香菜', 'I hate crowds', '我讨厌排队', 'I avoid seafood',
    "I don't drink alcohol", '我只吃素', '我怕高，不想坐缆车', 'My wife is pregnant, we need an easy itinerary',
    # mixed zh / en
    '我prefer quiet hotels', 'I 不吃辣', '我是vegetarian，有什么推荐？', 'no 香菜 please', 'we 喜欢 museums',
    # repository fixtures (reused verbatim)
    '我平时喜欢慢节奏的旅行，三天怎么排', 'I usually like quiet hotels', 'I keep kosher, I like museums',
    '我喜欢慢节奏的旅行', '我喜欢博物馆', 'I prefer slow trips', 'I like museums', '我喜欢住安静的酒店', 'I like quiet hotels',
    '我喜欢粤菜', '我喜欢佛山美食', '我喜欢吃辣', 'I like spicy food', '我不吃辣', 'I prefer quiet entrances',
    'I like mild food', '请记住，我不吃辣。', 'I prefer using quieter entrances at attractions.', 'I like the sleeper train',
    'I enjoy walking tours', 'I like halal food', 'I like kosher food', '我喜欢清真食物', 'Remember that I like halal food',
    'remember I always avoid spicy', 'I prefer luxury hotels.', '我喜欢豪华酒店。', 'Please remember that I prefer to stay in luxury hotels.',
    '记住，我喜欢住豪华酒店。', 'I prefer luxury hotels. I enjoy museums.', '我喜欢豪华酒店。我喜欢博物馆。',
    'I always prefer a slower travel pace.', '我平时喜欢慢节奏旅行。', 'I enjoy museums and architecture.', '我喜欢博物馆和历史。',
    'I prefer Cantonese cuisine.', '我不吃辣。', 'I prefer museums.', '请记住，我喜欢慢节奏旅行。', '请记住，我旅行时喜欢慢节奏。',
    'Please remember that I prefer a slow pace when I travel.', 'I prefer luxury travel experiences', 'I usually enjoy luxurious trips.',
    'I like upscale travel.', 'I prefer a luxury vacation.', '我喜欢豪华旅行体验。', '我通常偏好高端旅游。', '我偏好奢华的住宿。',
    '请记住，我偏爱安静的入口。', 'I like a slow pace', '我喜欢旅行时每一天都安排很多很多不同的活动。', 'I like 故宫',
    '我喜欢慢节奏。\n也喜欢博物馆。', 'I prefer a leisurely pace / 我喜欢轻松节奏', 'I now prefer spicy food', 'I enjoy art / 喜欢艺术',
    'I prefer slow travel.', 'I prefer packed travel.', 'I prefer simple stays.', 'I prefer relaxed travel', '我喜欢轻松行程',
    '本次3人；预算CNY1000每人；不含国际机票；抵达2026-11-02 09:30 Asia/Shanghai；本次母亲腿伤；请记住我长期不吃辣',
    # requests about how rather than what
    'No MSG please', 'Trains over planes please', '大床房', '要无烟房', '行程别太赶', '多安排点吃的', '能不能少走路',
    'Non-smoking room please', 'Lots of food, fewer temples', '安排得松一点', '海拔高的地方不去', 'nothing too touristy',
    # review 820452ee (P3-1): non-sensitive phrasings an earlier word list gated
    '怕冷', '怕热', '带娃', '低糖', '喜静', '不赶时间', '穷游', '五星级', '走不动', '少油少盐', '不吃内脏', '吃不惯西餐', '年纪大了',
    'Foodie', 'travelling solo', 'Light sleeper', 'Morning person', 'low salt', 'keto', 'Hidden gems only', 'Into street food',
    # more of the same kind: diet, pace, lodging class, company, stamina
    '口味重一点', '爱吃甜的', '只喝热水', '不喝咖啡', 'dairy-free please', 'no caffeine', '睡到自然醒', '中午要午休',
    'take it easy', 'need some downtime', '住好一点的', '四星就行', 'mid-range hotels', 'five-star only', '一个人旅行',
    '和闺蜜一起', 'honeymoon trip', 'with friends', '体力不太好', '不能久站', 'not very fit', "can't walk far", '小众一点',
    'off the beaten path', '地道的小馆子', 'Low energy these days', 'sun-sensitive, shade please',
    # bare slot values the local extractor accepts on their own
    'art and museums', 'local food', 'food markets', 'Sichuan cuisine', '川菜', '甜口', 'quiet entrances', '慢节奏旅行',
    'budget-friendly trips', 'family-friendly hotels', '城市漫步', '菜市场',
)

NO_PREFERENCE = (
    '成都有什么好吃的？', 'How do I get from Pudong Airport to the Bund?', '外国游客怎么用支付宝？', "What's the weather tomorrow?",
    '北京明天天气怎么样？', '从首都机场到天安门怎么走？', '故宫几点开门？', '上海地铁几点停运？', '高铁票在哪里买？',
    '微信支付能绑外国信用卡吗？', '中国的免签政策是怎样的？', '过境免签可以停留几天？', '去长城坐什么车？', '西安到兵马俑多远？',
    '杭州西湖门票多少钱？', '广州塔晚上几点关门？', '在中国怎么打车？', '火车站离市中心远吗？',
    'What time does the Forbidden City open?', 'How much is a metro ticket in Shanghai?', 'Is there a direct train from Beijing to Xi\'an?',
    'How long does the high-speed train to Hangzhou take?', 'Can foreigners use Alipay?', 'Where is the nearest ATM?',
    'Is it going to rain in Chengdu this weekend?', 'What are the opening hours of the Shanghai Museum?',
    'What is the 144-hour visa-free transit policy?', 'What should I see in Chongqing?', 'Where can I buy a SIM card at the airport?',
    'How far is the Summer Palace from downtown?', 'What is Peking duck?', 'What famous dishes does Guangzhou have?',
    'Which subway line goes to the Bund?', '深圳有什么好玩的地方？',
    # realistic questions the wide detector lets through (the cost of never losing a preference)
    'Do I need a visa to visit China?', '故宫门票多少钱？', 'Is the Bund crowded at night?', '外滩附近有什么酒店？',
    '颐和园要走多少路？', 'Is there no metro after midnight?',
)


def run():
    """Counts and misses; a PREFERENCE message is gated when the detector finds no cue in it."""
    preference_gated = [text for text in PREFERENCE if not has_preference_cue(text)]
    plain_gated = [text for text in NO_PREFERENCE if not has_preference_cue(text)]
    plain_let_through = [text for text in NO_PREFERENCE if has_preference_cue(text)]
    return dict(preference_total=len(PREFERENCE), preference_gated=len(preference_gated), preference_misses=preference_gated,
                no_preference_total=len(NO_PREFERENCE), no_preference_gated=len(plain_gated),
                no_preference_gated_rate=round(len(plain_gated) / len(NO_PREFERENCE), 3),
                no_preference_let_through=plain_let_through)


def main():
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['preference_gated'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
