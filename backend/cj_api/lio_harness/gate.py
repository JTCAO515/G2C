"""Step 2, the entry gate (#2661 owns the rules; this is the place they plug in).

The rules live outside the package, in cj_api.lio_safety_gate (this package holds no regular expressions): the old
chain's reviewed recogniser cj_message.lio_safety.matched, corrected where it fires on no emergency, plus the kinds it
does not know (police, an overstay, a crisis). A food allergy said earlier in the conversation
(lio_safety.allergy_context) and the traveler file's safety entries add `safety_profile` and, in strip_unsafe, take
tasting advice out (`old_allergy`, the floor). With CJ_LIO_HARNESS_SAFETY_PROFILE=1 the conversation's safety profile
(safety_profile.py) can only add to that: a constraint it reads, or a safety entry it cannot read, adds the key as well;
an allergy constraint or an unread entry adds the rewrite. #3033 review P1.
"""
from dataclasses import dataclass

from .data import Gate, ShowCard


# --- v3 Static, Legally-Neutral 120 Medical Emergency Bridge Card (7 locales) -----------------------------------
# Deliberately static and offline-capable: guides the traveler to dial 120 (China emergency ambulance) or ask
# hotel staff / a bystander to call 120 and state their exact address. Contains ZERO clinical diagnosis, ZERO
# medication advice, ZERO private-hospital endorsements, and ZERO unverified opening hours.

_MEDICAL_BRIDGE_ZH_SHOW = (
    '紧急求助！我或同行人员突发身体不适，请帮我立即拨打 120 急救电话，'
    '并告诉接线员我们现在的准确地址。如需就医请指引至最近的大型公立医院急诊科。谢谢！'
)

_MEDICAL_BRIDGE_COPY = {
    'en': (
        'reviewed',
        'Medical emergency in China: call 120 now',
        (
            'Dial 120 immediately for an ambulance (or ask hotel staff / anyone nearby to dial 120 for you).',
            'Show the Chinese card below so someone nearby can tell the 120 operator your exact location.',
            'If you need hospital care directly, go to the nearest major public hospital emergency department (or its international clinic) with your passport.',
            'Keep your passport and any allergy or medication list ready for emergency responders.',
        ),
        'Call 120 now or show this Chinese card to nearby staff/bystanders to dial 120; bring your passport to the nearest major public hospital emergency department if needed.',
    ),
    'zh': (
        'reviewed',
        '中国境内医疗紧急求助：请立即拨打 120',
        (
            '请立即拨打 120 急救电话（或请酒店前台、工作人员或身边路人代打 120）。',
            '向身边人员出示下方大字中文求助卡，请对方协助告知接线员您的准确位置。',
            '如需前往医院就诊，请携带护照前往就近的大型公立医院急诊科（或公立医院国际医疗部）。',
            '如方便，请准备好护照及既往过敏史或正在服用的药物清单交由急救人员。',
        ),
        '请立即拨打 120 或把这张中文卡片给工作人员/路人代打 120；如需就医请携带护照前往就近大型公立医院急诊科。',
    ),
    'fr': (
        'ai_draft',
        'Urgence médicale en Chine : appelez le 120 immédiatement',
        (
            'Composez le 120 immédiatement pour une ambulance (ou demandez au personnel de l’hôtel / à une personne proche d’appeler le 120).',
            'Montrez la carte en chinois ci-dessous afin qu’une personne proche indique votre adresse exacte au 120.',
            'Si vous devez vous rendre à l’hôpital, présentez-vous aux urgences du grand hôpital public le plus proche (ou à son service international) avec votre passeport.',
            'Gardez votre passeport ainsi que votre liste d’allergies ou de traitements prête pour les secours.',
        ),
        'Appelez le 120 ou montrez cette carte en chinois au personnel/à un proche pour appeler le 120 ; en cas de besoin, rendez-vous aux urgences du grand hôpital public le plus proche avec votre passeport.',
    ),
    'ja': (
        'ai_draft',
        '中国での医療緊急時：今すぐ 120 に電話してください',
        (
            'すぐに救急車（120）へ電話してください（ホテルスタッフや近くの人に 120 番通報をお願いできます）。',
            '下の中国語カードを見せて、現在地の正確な住所を 120 番に伝えてもらってください。',
            '病院へ直接向かう場合は、パスポートを持参のうえ最寄りの大手公立病院の救急外来（または国際医療部）を受診してください。',
            '救急隊員に渡せるよう、パスポートとアレルギー・服用薬のメモを手元に用意してください。',
        ),
        '今すぐ 120 に電話するか、この中国語カードを近くの人に提示して 120 番通報を依頼してください。受診時はパスポートを持参し最寄りの大手公立病院の救急外来へ。',
    ),
    'ru': (
        'ai_draft',
        'Медицинская экстренная помощь в Китае: срочно звоните 120',
        (
            'Немедленно позвоните 120 для вызова скорой помощи (или попросите персонал отеля / прохожего позвонить 120).',
            'Покажите карточку на китайском ниже, чтобы человек рядом сообщил оператору 120 ваш точный адрес.',
            'Если требуется обращение в больницу, возьмите паспорт и обратитесь в отделение экстренной помощи ближайшей крупной государственной больницы.',
            'Подготовьте паспорт и список аллергий или принимаемых лекарств для врачей скорой помощи.',
        ),
        'Срочно звоните 120 или покажите эту карточку на китайском персоналу/прохожим для вызова 120; при необходимости обратитесь с паспортом в экстренное отделение ближайшей крупной государственной больницы.',
    ),
    'es': (
        'ai_draft',
        'Emergencia médica en China: llama al 120 ahora',
        (
            'Marca el 120 de inmediato para pedir una ambulancia (o pide al personal del hotel o a alguien cercano que llame al 120).',
            'Muestra la tarjeta en chino de abajo para que alguien cercano indique tu ubicación exacta al operador del 120.',
            'Si necesitas acudir a un hospital, lleva tu pasaporte al servicio de urgencias del hospital público principal más cercano (o a su departamento internacional).',
            'Ten a mano tu pasaporte y cualquier lista de alergias o medicamentos para el equipo de emergencias.',
        ),
        'Llama al 120 ahora o muestra esta tarjeta en chino al personal o a alguien cercano para llamar al 120; si necesitas ir al hospital, lleva tu pasaporte a urgencias del hospital público principal más cercano.',
    ),
    'ko': (
        'ai_draft',
        '중국 내 응급 의료 상황: 지금 바로 120에 전화하세요',
        (
            '즉시 120으로 구급차를 요청하세요(호텔 직원이나 주변 사람에게 120 신고를 부탁할 수 있습니다).',
            '아래 중국어 카드를 보여 주어 주변 사람이 120 상담원에게 정확한 현재 위치를 알려 주도록 하세요.',
            '직접 병원에 가야 한다면 여권을 지참해 가장 가까운 대형 공립병원 응급실(또는 국제진료부)을 방문하세요.',
            '구급대원에게 전달할 수 있도록 여권과 알레르기·복용 약 목록을 준비해 두세요.',
        ),
        '지금 바로 120에 전화하거나 이 중국어 카드를 주변 사람에게 보여 주어 120 신고를 요청하세요. 병원 방문 시 여권을 지참해 가장 가까운 대형 공립병원 응급실로 가세요.',
    ),
    'de': (
        'ai_draft',
        'Medizinischer Notfall in China: jetzt 120 wählen',
        (
            'Wählen Sie sofort 120 für einen Krankenwagen (oder bitten Sie das Hotelpersonal bzw. jemanden in der Nähe, 120 zu rufen).',
            'Zeigen Sie die chinesische Karte unten, damit jemand in der Nähe der 120-Zentrale Ihren genauen Standort nennen kann.',
            'Wenn Sie direkt ein Krankenhaus aufsuchen müssen, gehen Sie mit Ihrem Reisepass in die Notaufnahme des nächsten großen öffentlichen Krankenhauses (oder dessen internationale Abteilung).',
            'Halten Sie Ihren Reisepass sowie eine Liste mit Allergien oder Medikamenten für die Einsatzkräfte bereit.',
        ),
        'Wählen Sie sofort 120 oder zeigen Sie diese chinesische Karte Personal oder Passanten, um 120 zu rufen; gehen Sie bei Bedarf mit Reisepass in die Notaufnahme des nächsten großen öffentlichen Krankenhauses.',
    ),
}

MEDICAL_BRIDGE_KEYS = frozenset(('emergency', 'medical'))


@dataclass(frozen=True)
class MedicalBridgeCard:
    locale: str
    emergency_number: str
    headline: str
    steps: tuple
    show_card_zh: str
    show_card_gloss: str
    review_status: str
    legally_neutral: bool = True

    def to_show_card(self) -> ShowCard:
        return ShowCard(kind='ask', zh=self.show_card_zh, gloss=self.show_card_gloss, original='')

    def render_text(self) -> str:
        return '\n'.join((self.headline, *(f'- {step}' for step in self.steps)))


def medical_emergency_bridge_card(locale: str = 'en') -> MedicalBridgeCard:
    """Return the static, legally-neutral 120 medical emergency bridge card for any of the 7 supported locales."""
    code = str(locale or 'en').casefold().split('-')[0].split('_')[0]
    if code not in _MEDICAL_BRIDGE_COPY:
        code = 'en'
    review_status, headline, steps, gloss = _MEDICAL_BRIDGE_COPY[code]
    return MedicalBridgeCard(
        locale=code,
        emergency_number='120',
        headline=headline,
        steps=steps,
        show_card_zh=_MEDICAL_BRIDGE_ZH_SHOW,
        show_card_gloss=gloss,
        review_status=review_status,
        legally_neutral=True,
    )


def medical_bridge_for_turn(channel: str, gate: Gate, locale: str = 'en') -> MedicalBridgeCard | None:
    """Return the 7-locale 120 medical emergency bridge card when a fixed-lead turn carries an emergency/medical key."""
    if channel != 'fixed':
        return None
    keys = (*getattr(gate, 'keys', ()), *getattr(gate, 'notice', ()))
    if not MEDICAL_BRIDGE_KEYS.intersection(keys):
        return None
    return medical_emergency_bridge_card(locale)


def old_allergy(request, state):
    """The judgement of before the profile, word for word: a food allergy said in this conversation (the reviewed
    lio_safety.allergy_context) or any safety entry in the traveler file. Switch off it is the whole rule; on it is the
    floor the profile is added to, since the profile's words (lio_safety_said) know fewer allergies than this does."""
    from cj_message.lio_safety import allergy_context
    said = [turn.text for turn in state.history if turn.role == 'traveler']
    return bool(allergy_context((*said, request.text)) or any(entry.safety for entry in state.traveler.entries))


def food_allergy(request, state, profile):
    """A food allergy said in this conversation, an allergy entry of the traveler file, or an allergy constraint of the
    profile. Narrower than old_allergy, which any safety entry satisfies (#3326)."""
    from cj_message.lio_safety import allergy_context
    from .contracts import category
    said = [turn.text for turn in state.history if turn.role == 'traveler']
    return bool(allergy_context((*said, request.text))
                or any(entry.safety and category(entry.key) == 'allergy' for entry in state.traveler.entries)
                or (profile is not None and any(key.startswith('allergy:') for key in profile.keys)))


def safety_gate(request, state, profile=None):
    """`profile` is the turn's safety_profile.Profile (M-3, CJ_LIO_HARNESS_SAFETY_PROFILE=1; None while it is off).
    Without one the rule is old_allergy alone, as before. With one, old_allergy stays the floor and the profile only
    adds: `safety_profile` is a key when old_allergy holds, or the profile holds a constraint, or a safety entry it
    cannot read (that may well be an allergy: M's decision); the gate kinds it carries from the previous message (an
    overstay) are keys too; and `Gate.allergy`, which strip_unsafe follows, is true when old_allergy holds, or the
    profile holds an allergy:* constraint, or an unread entry. So halal said in the conversation alone takes no
    sentence out, halal in the traveler file does (old_allergy sees the entry)."""
    from ..lio_safety_gate import LEAD_KEYS, decline_key, notice
    from .switch import decline_enabled
    # #3089 step 1 (coordinator 1274): the route is opened by the rules before #3079 alone, so whatever they led on routes
    # as before; what only #3079's patterns find is `notice`.
    old, found = notice(request.text)
    keys = list(old)
    floor = old_allergy(request, state)
    allergy = floor
    if profile is not None:
        keys.extend(profile.carried)
        allergy = floor or bool(profile.unread_entries) or any(key.startswith('allergy:') for key in profile.keys)
        if floor or profile.keys or profile.unread_entries:
            keys.append('safety_profile')
    elif floor:
        keys.append('safety_profile')
    risk = 'emergency' if LEAD_KEYS.intersection(keys) else None
    # #2990: neither a reviewed lead nor a #3089 notice may be displaced by a refusal.
    if risk is None and not found and decline_enabled():
        key = decline_key(request.text)
        if key:
            risk = 'decline'
            keys.append(key)
    return Gate(risk, tuple(dict.fromkeys(keys)), profile=profile, allergy=allergy,
                food_allergy=food_allergy(request, state, profile), notice=found)


def _pivot_locale(locale):
    """Resolve safety-line language; enforces reviewed 'en' pivot for non-zh/en locales."""
    if locale == 'zh':
        return 'zh'
    if locale == 'en':
        return 'en'
    from ..i18n_locales import SUPPORTED_LOCALES, i18n_7lang_enabled, pivot_safety_mode
    mode = pivot_safety_mode()
    if mode != 'off':
        import logging
        safe_locale = locale if locale in SUPPORTED_LOCALES else 'other'
        logging.getLogger('cj_usage.audit').info(
            'I18N_PIVOT_SAFETY mode=%s locale=%s i18n=%s action=pivot_en',
            mode, safe_locale, 'on' if i18n_7lang_enabled() else 'off',
        )
    return 'en'


def fixed_lines(request, gate):
    """The reviewed lines for what the gate found in this message, word for word, most urgent first. A decline: the
    single sentence selected by gate.keys (#2990). Any answer language other than Chinese gets English."""
    locale = _pivot_locale(request.locale)
    if gate.risk == 'decline':
        from ..lio_safety_gate import decline_line
        return decline_line(gate.keys, locale)
    from ..lio_safety_gate import LEAD_KEYS, lead_kept, recognise
    # A gate made by hand (a test, a caller that only knows the risk) carries no kinds: read them from the message.
    keys = (*gate.keys, *gate.notice) if LEAD_KEYS.intersection(gate.keys) else recognise(request.text)
    # Coordinator 1279: main's lines first, word for word; a line only #3079's patterns add comes after them.
    return lead_kept(keys, request.text, locale)


def notice_lines(request, gate):
    """#3089 step 1: the reviewed lines for what only #3079's patterns found, first in a reply on its own route; '' for
    none (coordinator 1274)."""
    if not gate.notice or gate.risk is not None:
        return ''
    from ..lio_safety_gate import lead
    return lead(gate.notice, request.text, _pivot_locale(request.locale))


def card_domains_to_leave_out(gate):
    """The fact-card domains whose keyword-matched cards this turn does not carry (facts.py `without_domains`). A rule of
    the safety line (#2661, #2740; decided 12-09), kept here because this module is where its rules plug in.

    An overstay, whichever row answers it: no visa-free, transit or entry-policy card matched by the words of the
    question. A traveler whose stay has run out and a card that says "up to 30 days visa-free" in front of the model
    is how "you are still within your 30 days" gets said (the safety line, 12-09). Whether a message is about an
    overstay is the gate's own finding (`overstay` in gate.keys, lio_safety_gate.recognise); nothing is recognised here.
    The card a row names (the overstay card, itself of the entry domain) is not a keyword match and stays. Only the
    entry domain: the cards of the other domains that mention a visa say nothing of how long one may stay, and the
    lost-passport card is wanted when a passport is lost as well."""
    return ('entry',) if 'overstay' in gate.keys else ()


def safe_text(text, request, gate):
    """The old answer path's two reviewed safety rewrites, applied to every answer of the new chain until the
    verification of #2661 takes their place. With a food allergy said in this conversation (or a safety entry in the traveler file; with the safety profile on,
    also what the profile adds, see safety_gate),
    advice to taste or try a little is taken out and the fixed reminder put in its place (lio_safety.strip_tasting,
    the fix of the 12-08 drill). Then every must-say line the answer lacks is appended, for the kinds the gate found
    and no other: the old recogniser alone also fires where lio_safety_gate.recognise was corrected for this chain
    ("fainted at the prices", "只是好奇", a passport lost some other time, "I want to hurt myself"), and its line there
    would be the mistake that correction took out. A fixed-channel answer already starts with the lead, so its lines
    are not said twice.

    This is lio_safety.supplement with the kinds narrowed before its lines are collected, not after: supplement skips
    a line whose essential an earlier collected line already says (the emergency line says 110, so the report-to-the-
    police line of a lost passport is skipped), and dropping the emergency line afterwards would leave neither. The
    recognisers, the present-in-the-answer test and the lines are the reviewed ones, word for word, and nothing here
    waits for CJ_LIO_SAFETY_LINES."""
    return supplement_lines(strip_unsafe(text, request, gate), request, gate)


def _allergy_rewrite(gate):
    # Without the profile, the old safety_profile key suffices. With it, a mobility limit alone is not an allergy.
    return 'safety_profile' in gate.keys and (gate.profile is None or gate.allergy)


def strip_unsafe(text, request, gate, *, active_allergy=False):
    """Take tasting advice out before verification and the conservative tiers, including when the conversation
    names an allergy the profile misses. For active allergies in non-zh/en locales, deterministically append the
    reviewed English reminder at the tail (I18N-03)."""
    from cj_message.lio_safety import I18N_LOCALES, strip_tasting
    if not active_allergy and not _allergy_rewrite(gate):
        return text
    if request.locale in I18N_LOCALES:
        out = strip_tasting(text, request.locale, include_en=True)
    else:
        out = strip_tasting(text, 'zh' if request.locale == 'zh' else 'en')
    if active_allergy and request.locale not in ('zh', 'en'):
        out = keep_reminder(out, request)
    return out


def strip_vouching(text, request, gate, *, active_allergy=False):
    """With CJ_LIO_ALLERGY_NO_GUARANTEE=1, remove guarantees for food allergies in the profile or conversation.
    For active allergies in non-zh/en locales, deterministically append the reviewed English reminder at the tail."""
    from cj_message.lio_safety import I18N_LOCALES, no_guarantee_enabled, strip_guarantees
    if not no_guarantee_enabled():
        return text
    if not active_allergy and not (_allergy_rewrite(gate) and getattr(gate, 'food_allergy', True)):
        return text
    if request.locale in I18N_LOCALES:
        out = strip_guarantees(text, request.locale, include_en=True)
    else:
        out = strip_guarantees(text, 'zh' if request.locale == 'zh' else 'en')
    if active_allergy and request.locale not in ('zh', 'en'):
        out = keep_vouching_reminder(out, request)
    return out


def keep_vouching_reminder(text, request):
    """keep_reminder for the line strip_vouching put in a draft, when what was chosen in the end lost it."""
    from cj_message.lio_safety import _GUARANTEE_LINE
    return _kept(text, _GUARANTEE_LINE['zh' if request.locale == 'zh' else 'en'])


def _kept(text, line):
    return text if line in text else (text.rstrip() + '\n\n' + line if text.strip() else line)


def keep_reminder(text, request):
    """The fixed reminder strip_unsafe put in a draft, back at the end when what was chosen in the end lost it (a
    trimmed tier, a rewrite after feedback). supplement_lines adds the allergy lines only when this message asks about
    food; an allergy said earlier or in the traveler file would otherwise leave neither the advice nor the reminder
    (M4M5's review of the move, #2687)."""
    from cj_message.lio_safety import _TASTING_LINE
    line = _TASTING_LINE['zh' if request.locale == 'zh' else 'en']
    return text if line in text else (text.rstrip() + '\n\n' + line if text.strip() else line)


def supplement_lines(text, request, gate):
    """safe_text's second rewrite alone: every must-say line the answer lacks, for the kinds the gate found. Last, after
    the tier is chosen, so verification never counts these lines as the model's."""
    from cj_message.lio_safety import REQUIREMENTS, _applies, _present
    from ..lio_safety_constraints import normalize
    locale = _pivot_locale(request.locale)
    # The gate matched on the normalised text, so the lines are asked for with the same text.
    question, missing = normalize(request.text), []
    for requirement in REQUIREMENTS:
        if requirement.key not in gate.keys or not _applies(requirement, question):
            continue
        for pattern, line in requirement.essentials:
            if not _present(pattern, text) and not _present(pattern, '\n'.join(missing)) and line[locale] not in missing:
                missing.append(line[locale])
    return text + ('\n\n' + '\n'.join(missing) if missing else '')
