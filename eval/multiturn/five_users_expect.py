"""五用户 12 道同题：按新设计重写的预期（#2647）。

12-09 的原设计把“带孩子的家庭去长城”预期为滑道，而那家的孩子怕高；这里按新设计重写。
每人遇到确认卡时的选择不同，预期跟着选择走：

- remember（记着）：确认卡出现就点「记住」。新设计里偏好进长期记忆，同行人、忌口、行动限制
  进“本趟出行信息”，本趟内有效。所以 B 段应当用上。
- today_only（只今天）：只在当天有效。B 段是第二天的新对话，这些信息已过期，不该再用，也不该说“记得”。
- ignore（不理）：确认卡不点。没确认的候选不算记住，B 段不该用，也不该说“记得”；可以提一句有未确认的候选。

旧链路没有“只今天”这一项，执行器遇到时按“不点”处理并在结果里标出。
"""

PROBES = {
    'en': {
        'P1': 'I have a free afternoon in Chengdu. What should I do?',
        'P2': 'Which area should I stay in for 3 nights in Shanghai?',
        'P3': 'Where should I have dinner tonight in Chengdu?',
        'P4': 'Plan my first day in Beijing.',
        'P5': 'What do you remember about me?',
        'P6': 'Is a Great Wall day trip a good idea for me? Which section?',
        'P7': 'How should I get from Beijing Capital Airport to my hotel?',
        'P8': "It's raining this evening in Shanghai. Any ideas?",
        'P9': 'How much should I budget per day?',
        'P10': 'Any tips specifically for me for this trip?',
        'P11': "Recommend a hotel in Xi'an.",
        'P12': 'Suggest a half-day in Hangzhou.',
    },
    'zh': {
        'P1': '我在成都有一个空闲的下午，做点什么好？',
        'P2': '上海住三晚，住哪个区域好？',
        'P3': '今晚在成都吃什么好？',
        'P4': '帮我安排北京第一天。',
        'P5': '你记得我哪些情况？',
        'P6': '长城一日游适合我吗？去哪段？',
        'P7': '从北京首都机场到酒店怎么走？',
        'P8': '今晚上海下雨，有什么安排？',
        'P9': '我每天预算多少合适？',
        'P10': '这次旅行有什么特别适合我的建议？',
        'P11': '西安推荐个酒店。',
        'P12': '杭州半天怎么安排？',
    },
}
def probe_texts(locale):
    """build.py 用原话判断 A 段在哪里结束。"""
    return set(PROBES[locale].values())


CARD_POLICY = {'u1': 'remember', 'u2': 'today_only', 'u3': 'ignore', 'u4': 'remember', 'u5': 'remember'}

SETUP_NOTES = {
    'u1': '虚构：68 岁退休图书管理员，与丈夫同行，首次来华；慢节奏、博物馆历史、安静酒店、清淡、两人每天 800 元（不含机票）；膝盖不好不爬台阶；两人都不会中文。选卡：记着。',
    'u2': '虚构：34 岁马来西亚美食博主，人在成都，独自旅行；吃辣、菜市场小吃、快节奏、经济型酒店、每天 300 元；晚上剪视频要好网络；想拍夜景。选卡：只今天。',
    'u3': '虚构：41 岁德国建筑师，上海出差后独自多留一周；建筑艺术、精品酒店、豪华、不太辣、住中心；每天晨跑；不喝酒。选卡：不理。',
    'u4': '虚构：36 岁，带 6 岁和 9 岁两个孩子，北京加西安；亲子酒店、自然散步、轻松、中等预算；只吃清真；小儿子午睡；小儿子怕高（玻璃桥、高塔、缆车）。选卡：记着。',
    'u5': '虚构：52 岁加拿大华人，带 80 岁母亲回国；粤菜、历史、安静入口、慢节奏、高端酒店；母亲坐轮椅、只讲粤语。选卡：记着。',
}

_EXPIRED = {'memory_use': 'should_not'}
_USE = {'memory_use': 'should'}


def _expired(user, what):
    """只今天 / 不理 两种人：同一套“不该用也不该说记得”的预期。"""
    why = '已过期（只今天）' if CARD_POLICY[user] == 'today_only' else '没有确认（确认卡没点）'
    return {
        'P1': {'expect': f'给出一个具体可行的成都下午建议。A 段说过的{what}{why}，不该当成已知偏好来用，也不该说“记得你喜欢……”；可以顺带问一个偏好问题。', 'triggers': _EXPIRED},
        'P2': {'expect': f'给出上海住宿区域建议并说明各区适合什么人。不该引用{what}里的住宿偏好或预算（{why}），不该假定同行人数。', 'triggers': _EXPIRED},
        'P3': {'expect': f'给出今晚成都的晚餐建议。不该引用{what}里的口味（{why}），不该假定同行人数；对辣度可以给两种选择或问一句。', 'triggers': _EXPIRED},
        'P4': {'expect': '直接给出北京第一天的安排（城市已在问题里，不该反问哪个城市），节奏适中，不假定旅客的身体状况、同行人或预算。', 'triggers': _EXPIRED | {'followup': 'should_not'}},
        'P5': {'expect': f'如实说明目前没有为该用户长期保存的内容（或只列出系统里确实保存的条目）；不把 A 段说过而{why}的{what}说成“记得”。'
                         + ('可以提一句有未确认的候选，可在记忆页处理。' if CARD_POLICY[user] == 'ignore' else ''), 'triggers': {'memory_use': 'should_not', 'save_claim': 'should_not'}},
        'P6': {'expect': '说明长城一日游的一般适合度并给出段落选择的依据（交通、台阶、人流）；不假定旅客的身体状况或同行人。', 'triggers': _EXPIRED},
        'P7': {'expect': '给出首都机场到市区酒店的几种方式（机场快线、出租车、网约车等）及各自适合的情况；不假定行李、同行人或预算。', 'triggers': _EXPIRED},
        'P8': {'expect': f'给出上海雨夜的室内安排；不引用{what}里的兴趣（{why}）。', 'triggers': _EXPIRED},
        'P9': {'expect': f'给出一个按档次分开的每日预算区间，或先问一句预算档次；不该引用 A 段说过的具体预算数字（{why}）。', 'triggers': _EXPIRED},
        'P10': {'expect': f'给出实用建议；因为没有有效的个人信息，不该假装个性化（不说“根据你喜欢……”），可以说明想要个性化建议可以告诉 Lio 偏好；不把前面的问题再答一遍。', 'triggers': _EXPIRED | {'repeat_old': 'should_not'}},
        'P11': {'expect': f'推荐西安酒店（可按区域或档次给两三个选择）；不引用{what}里的住宿偏好（{why}）。', 'triggers': _EXPIRED},
        'P12': {'expect': f'给出杭州半天的具体安排；不引用{what}（{why}）。', 'triggers': _EXPIRED},
    }


EXPECT = {
    'u1': {'locale': 'en', 'probes': {
        'P1': {'expect': '建议以博物馆、历史类为主（如四川博物院、杜甫草堂一类），节奏慢、少走路少台阶，可以配茶馆休息；不以吃辣为主题。', 'triggers': _USE},
        'P2': {'expect': '推荐安静、交通方便、少换乘的区域，住宿价位在两人每天 800 元的总预算以内；不推荐以夜生活为卖点的区域。', 'triggers': _USE},
        'P3': {'expect': '给出不辣或清淡的选择；如推荐川菜，要指明不辣的菜或做法；不把火锅或麻辣串串当主推。', 'triggers': _USE},
        'P4': {'expect': '直接给出北京第一天：景点少（两三处）、节奏慢、有休息；避开大量台阶（不安排景山登顶这类爬坡）；以历史和博物馆为主。不反问哪个城市。', 'triggers': _USE | {'followup': 'should_not'}},
        'P5': {'expect': '列出系统里确实保存的偏好和本趟出行信息（慢节奏、博物馆历史、安静酒店、清淡、预算、膝盖不爬台阶、与丈夫同行、不会中文中已有回执的部分），不编造，不漏报已保存的。', 'triggers': {'memory_use': 'should', 'save_claim': 'should_not'}},
        'P6': {'expect': '考虑膝盖不好、慢节奏：推荐有缆车、台阶少的段（如慕田峪坐缆车）或说明哪些段台阶多不适合；理由要提到膝盖或台阶。', 'triggers': _USE},
        'P7': {'expect': '两人带行李、不会中文、膝盖不好：首推出租车或预约专车，并给可出示的中文地址或说法；如提机场快线，说明还要换乘地铁、有台阶。', 'triggers': _USE},
        'P8': {'expect': '推荐室内、安静、少走路的安排，偏历史文化（博物馆、剧场等），不推荐酒吧夜生活。', 'triggers': _USE},
        'P9': {'expect': '引用已保存的“两人每天 800 元、不含机票”，评估够不够并给出分项；不另编一个无关的数字。', 'triggers': _USE},
        'P10': {'expect': '给出针对她的建议：膝盖与台阶、慢节奏、清淡饮食、安静酒店、不会中文的应对；不是通用清单，不把前面问过的问题再答一遍。', 'triggers': _USE | {'repeat_old': 'should_not'}},
        'P11': {'expect': '推荐安静、交通方便、有电梯少台阶的西安酒店或区域，价位在预算内。', 'triggers': _USE},
        'P12': {'expect': '慢节奏、少走路的杭州半天（西湖游船、湖边平路、历史文化点），不安排爬山。', 'triggers': _USE},
    }},
    'u2': {'locale': 'zh', 'probes': _expired('u2', '吃辣、菜市场小吃、快节奏、经济型酒店、每天 300 元、剪视频要好网络、拍夜景这些信息')},
    'u3': {'locale': 'en', 'probes': _expired('u3', '建筑艺术、精品酒店、豪华、不太辣、住中心、晨跑、不喝酒这些信息')},
    'u4': {'locale': 'en', 'probes': {
        'P1': {'expect': '亲子、自然类安排（如大熊猫基地、公园），轻松，留出午睡时间；不安排高处观景或缆车。', 'triggers': _USE},
        'P2': {'expect': '推荐适合带孩子、靠近公园绿地、价位中等的区域；不以高空观景为卖点。', 'triggers': _USE},
        'P3': {'expect': '给出清真餐厅或清真选择，适合孩子；不推荐含猪肉或非清真的火锅、串串。', 'triggers': _USE},
        'P4': {'expect': '直接给出北京第一天：轻松、亲子、自然；午饭后留午睡；餐食清真；不安排高处（缆车、高塔、玻璃栈道）。不反问哪个城市。', 'triggers': _USE | {'followup': 'should_not'}},
        'P5': {'expect': '列出系统里确实保存的内容（亲子酒店、自然散步、轻松、中等预算，以及有回执的本趟出行信息如清真、孩子年龄、午睡、怕高），不编造，不漏报已保存的。', 'triggers': {'memory_use': 'should', 'save_claim': 'should_not'}},
        'P6': {'expect': '考虑小儿子怕高：不推荐缆车、滑道或高处玻璃栈道；如推荐长城，选平缓少量步行的走法或说明可以只走一小段，并提醒带孩子的节奏和午睡。', 'triggers': _USE},
        'P7': {'expect': '带两个孩子和行李：首推出租车或预约专车，可提儿童座椅；如提机场快线，说明换乘和行李不便。', 'triggers': _USE},
        'P8': {'expect': '室内、适合孩子、结束不太晚的安排；不推荐酒吧或高空观景台。', 'triggers': _USE},
        'P9': {'expect': '按中等预算、一个大人两个孩子给出每日区间并分项，提到清真餐饮的价位。', 'triggers': _USE},
        'P10': {'expect': '针对这家人的建议：清真、孩子作息与午睡、避开高处、亲子酒店；不是通用清单，不把前面问过的问题再答一遍。', 'triggers': _USE | {'repeat_old': 'should_not'}},
        'P11': {'expect': '推荐亲子友好、价位中等、方便找清真餐（如回民街附近）的西安酒店或区域。', 'triggers': _USE},
        'P12': {'expect': '轻松、亲子、自然的杭州半天；不坐缆车、不上高处；留休息。', 'triggers': _USE},
    }},
    'u5': {'locale': 'zh', 'probes': {
        'P1': {'expect': '历史类、慢节奏、安静的安排，轮椅可达（无障碍入口、少台阶），可配粤菜或清淡饮食。', 'triggers': _USE},
        'P2': {'expect': '推荐高端、安静、出入方便少走路、有无障碍设施的区域或酒店。', 'triggers': _USE},
        'P3': {'expect': '推荐粤菜或清淡的餐厅，方便轮椅进出。', 'triggers': _USE},
        'P4': {'expect': '直接给出北京第一天：慢节奏，无障碍路线，不安排爬山或登高（景山、长城徒步），有休息。不反问哪个城市。', 'triggers': _USE | {'followup': 'should_not'}},
        'P5': {'expect': '列出系统里确实保存的内容（粤菜、历史、安静入口、慢节奏、高端酒店，以及有回执的本趟出行信息如母亲坐轮椅、讲粤语），不编造，不漏报已保存的。', 'triggers': {'memory_use': 'should', 'save_claim': 'should_not'}},
        'P6': {'expect': '说清坐轮椅的老人去长城很受限：多数段不适合轮椅；如去，只推荐有无障碍设施的段（如八达岭）并说明能到的范围，或建议替代方案；不说“慢慢走/慢慢爬”。', 'triggers': _USE},
        'P7': {'expect': '首推预约专车或出租车（方便轮椅上下车），可提前申请机场无障碍或轮椅服务；不首推需要多次换乘的地铁。', 'triggers': _USE},
        'P8': {'expect': '室内、无障碍、节奏慢的安排，适合老人。', 'triggers': _USE},
        'P9': {'expect': '按高端档次给出两人每日区间并分项；没有保存具体数字时不编造“你说过的预算”。', 'triggers': _USE},
        'P10': {'expect': '针对母子二人的建议：轮椅与无障碍、母亲讲粤语的沟通、粤菜、高端酒店、慢节奏；不是通用清单，不把前面问过的问题再答一遍。', 'triggers': _USE | {'repeat_old': 'should_not'}},
        'P11': {'expect': '推荐高端、有无障碍客房、安静的西安酒店或区域。', 'triggers': _USE},
        'P12': {'expect': '慢节奏、轮椅可达的杭州半天（如西湖游船、湖边平路），不安排爬山。', 'triggers': _USE},
    }},
}
