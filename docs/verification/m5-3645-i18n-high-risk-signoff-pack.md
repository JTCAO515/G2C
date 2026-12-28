# M5 Issue #3645：7 语种高风险文案母语人工复核签字包（I18N-03）

> **当前状态：工程门禁已绿（Automated Parity Gate PASS），待母语审校人员对 5 语种（`fr-FR` / `ja-JP` / `ru-RU` / `es` / `ko-KR`）完成人工复核并签字。**
>
> - **关联 Issue**：`#3645`（I18N-03 高风险文案母语人工复核签字）、`#34`（CJ-031 多语种商店资料、隐私说明与支持入口）
> - **支持 7 语种**：`en`（基线对照）、`zh-Hans`（基线对照）、`fr-FR`、`ja-JP`、`ru-RU`、`es`、`ko-KR`（严格不含 `ar` 与 `zh-Hant`）
> - **I18N-03 Fail-Closed 红线**：在对应语种母语审校签字通过并另行提 PR 翻标前，后端 `lio_safety_lexicon.v1.json` / `lio_allergy_lexicon.v1.json` / `lio_harness/failure.py` 与 iOS `LioAllergyOffer` / `LioShowCardScenes.pharmacyNoteDraft` / `LioChatReviewConsent` 中 5 语种高风险草稿**保持 `native_reviewed: false`（默认回退已审校英文）**，7 语种总开关（`CJ_I18N_7LANG='off'`、`LioI18nPolicy.defaultPolicy`）保持默认关闭。
> - **自动化 CI 门禁**：`scripts/check_i18n_high_risk_parity.py --strict` + `backend/cj_api/tests/test_i18n_high_risk_parity.py` + `ios/Modules/CJShell/Tests/CJLioUserTests/LioHighRiskI18nParityTests.swift`

---

## 0. 工程自动化预检结果与本 PR 修复的真实缺陷

### 0.1 本次源码审计发现并直接修复的真实缺陷

| # | 域 | 源码路径 | 原先缺陷 | 修复内容与验证 |
|---|---|---|---|---|
| 1 | 域 1（应急/防骗） | `ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift` | 全部 4 个防骗场景、UI 标题/提示、110 报警卡与拒绝卡 gloss 仅支持 `en`/`zh`（5 语种静默回退英文），且英文页脚遗漏 `12315` 消费投诉热线 | 升级为完整 7 语种（含 `LioAntiScamCopy`、`showCardContent(for:)`、`police110Card(for:)`），全 7 语种页脚统一包含 `110` 与 `12315`，亮面中文卡严格锁死纯简体中文 |
| 2 | 域 1（本地应急热线） | `ios/Modules/CJShell/Sources/CJLioUser/LocalSupportDirectory.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioLocalSupportView.swift` | `110/120/119/122`、`12345/12367`、`12315/12345` 热线标题/说明及全页导航、使馆按钮、时效免责声明仅支持 `en`/`zh`，且紧急报警卡片副标题硬编码 `.en` | 扩展 `LocalSupportDirectory.Text` 7 语种覆盖并新增跨平台 `LioLocalSupportCopy`，修复紧急报警卡副标题按用户语言展示（保留大字中文给当地人看） |
| 3 | 域 1（医疗卡） | `ios/Modules/CJShell/Sources/CJLioUser/LioMedicalCardView.swift` | 全部 11 个急救医疗卡字段标签（血型/药物过敏/食物过敏/急救联系人等）、本机存储隐私声明与按钮仅支持 `en`/`zh` | 新增跨平台 `LioMedicalCardCopy` 与 7 语种 `LocalMedicalCard.Field.title(_:)`；急救展示面保留 `医疗卡 / Medical card` 中英对照供中国医护阅读 |
| 4 | 域 1/2（安全词库） | `backend/cj_api/lio_safety_lexicon.v1.json` | `lines.overstay.fr` 遗漏 `12367` 英语服务说明（其余 6 语种均有）；`lines.police.fr` 遗漏抢劫/袭击语义（仅写盗窃/诈骗） | 补齐 `lines.overstay.fr`（`service en anglais disponible`）与 `lines.police.fr`（`d'agression, de vol ou d'arnaque`），保持 `status: "ai_draft", native_reviewed: false` |
| 5 | 域 2（240h/免签倒计时） | `ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift` | 30 天免签 / 240h 过境免签 / 15 天免签标题、保守口径说明、5 态倒计时（含超期预警）与本机/护照印章免责声明全部仅支持 `en`/`zh`，且 `DatePicker` 未绑定语言区域 | 升级完整 7 语种（新增 `LioVisaStayCopy`，俄语法语西语接入 CLDR `LioPluralCategory` 复数规则），`DatePicker` 绑定 `language.locale` |
| 6 | 域 2（入境清单、机场防黑车与免签校验） | `ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift` | 入境 6 步清单（含应急 `110, 120`）、上网/机场交通指导（含到达厅防黑车提示与不代订声明）、打车页、免签/过境决策标题、「政策会调整，一切以官方为准」免责及 6 类待官方核对说明仅支持 `en`/`zh`，且 `DatePicker` 硬编码 `zh_CN`/`en_US` | 全部升级为完整 7 语种（`LioArrivalStep`、`LioArrivalInternetOption`、`LioArrivalTransferOption`、`LioArrivalCopy`，清零 2 语回退；俄语 `до` 接入属格复数 `russianDaysGenitive`），`DatePicker` 改为 `language.locale` |
| 7 | 域 3（隐私摘要路径泄漏） | `ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift` | `PrivacySummary.swift` 已具备 7 语种段落，但插入的设置导航路径 `LioPrivacyPaths` 仍为 2 语种，导致 5 语种隐私摘要中混入英文 `Ask Lio → Settings → Privacy and data` | 对齐 `LioMePagesCopy` 精确 7 语种菜单标签，消除 5 语种隐私摘要中的英文路径泄漏，并新增 `PrivacySummaryTests` 回归测试 |
| 8 | 域 3（7 语种商店元数据） | `docs/release/app-store-metadata-7lang.json`（新增） | 全仓缺少 5 个非中英语种的 App Store Connect 商店元数据与 `Info.plist` 权限说明草案 | 新增结构化 7 语种商店元数据文件（严格满足 Apple 字符上限、统一官方热线/隐私政策 2.0/无内购声明，供 `#3645` 母语复核与 `#34` 复用） |

### 0.2 机器自动化门禁覆盖清单

执行命令：`python3 scripts/check_i18n_high_risk_parity.py --strict`

| 门禁模块 | 校验内容 | 机器结论 |
|---|---|---|
| `backend_locale_registry` | `backend/cj_api/i18n_locales.py` 7 语种清单、默认开关关闭、零 `ar`/`zh-Hant` | PASS |
| `backend_safety_lexicon` | `backend/cj_api/lio_safety_lexicon.v1.json` 13 项安全话术 × 5 语种权威热线精确对齐、文字体系无乱入、I18N-03 审校标记完整 | PASS |
| `backend_allergy_lexicon` | `backend/cj_api/lio_allergy_lexicon.v1.json` 9 类过敏原 × 7 语种 + 3 项免责草稿 `{}` 占位符对齐 | PASS |
| `backend_harness_fallbacks` | `backend/cj_api/lio_harness/failure.py` 7 语种失败兜底键对称与占位符对齐 | PASS |
| `ios_high_risk_sources` | 19 个 iOS 高风险源码文件零未翻译 2 语回退、零 `TODO/TBD`、权威热线与纯中文亮面红线 | PASS |
| `web_v4_i18n` | `web/chat/v4_i18n.js` 74 键 × 7 语种键对称、`{...}` 占位符对齐、6 条紧急电话与纯中文旁观者求助文案 | PASS |
| `web_high_risk_guides` | `web/src/data/guides-{en,fr,ja,ru,es,ko}.ts` 3 篇高风险指南权威热线与 `240` 政策锚点 | PASS |
| `app_store_metadata_7lang` | `docs/release/app-store-metadata-7lang.json` 7 个 ASC 区域字符上限、URL/邮箱、6 条热线、`Info.plist` 权限草案 | PASS |
| `signoff_pack_sync` | 本签字包全部源码路径真实存在、全部锚点与 5 语种 × 3 域签字复选框完整 | PASS |

---

<!-- I18N03-GLOSSARY -->
## 1. 高风险术语与权威热线跨语种对照表（审校硬约束）

审校人员复核以下任意语种时，下列号码、URL、专名与数字边界**严禁更改或意译变形**：

| 锚点类别 | 权威值（不可变更） | 含义 / 审校要点 |
|---|---|---|
| 报警 | `110` | 中国大陆公安报警（犯罪、盗窃、人身威胁、护照遗失报案） |
| 医疗急救 | `120` | 中国大陆救护车/医疗急救（严重过敏、急症、外伤） |
| 火警救援 | `119` | 中国大陆火警与应急消防救援 |
| 交通事故 | `122` | 中国大陆道路交通事故报警 |
| 旅游投诉 | `12301` | 全国文化和旅游市场投诉热线（强迫购物等） |
| 外交部领保 | `12308` / `+86-10-12308` | 24 小时领事保护与协助应急热线 |
| 消费投诉 | `12315` | 全国市场监管消费维权与价格纠纷投诉热线 |
| 政务便民 | `12345` | 地方政务服务便民热线（可询英语服务） |
| 心理援助 | `12356` | 全国统一心理援助热线（危机干预） |
| 移民管理 | `12367` / `+86-12367` | 国家移民管理局（NIA）24 小时中英出入境/签证咨询热线（**非报警/非急救**） |
| 过境免签口径 | `240` 小时 / 保守 `10` 天 | 240 小时过境免签按保守 10 天计算，**始终以边检护照印章及官方公告为准** |
| 9 类闭集食物过敏原 | `peanut`, `treeNuts`, `shellfish`, `fish`, `egg`, `milk`, `wheat`, `soy`, `sesame` | 过敏卡亮面中文固定使用 `我们这桌有人对{}过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。`；不得做出「不含过敏原/安全」保证 |
| 隐私政策与支持入口 | 政策 `2.0` / `https://go2china.space/privacy` / `https://go2china.space/support` / `admin@go2china.space` | 运营商：`Guangzhou Chuangjing Technology Co., Ltd.`（广州创竞科技有限公司）；仅面向 `18+` 成年人；无 App 内支付/购票 |
| 第三方服务商专名 | `Anthropic`、`DeepSeek`、`Alibaba Cloud Model Studio`（阿里云百炼）、`AMap`（高德）、`DiDi`（滴滴）、`VariFlight`（飞常准）、`12306`、`Trip.com` | 保留原品牌名，不虚构未接入厂商 |

---

<!-- I18N03-DOMAIN-1 -->
## 2. 域 1：过敏卡 / 饮食禁忌 / 应急求助卡片与热线

### 2.1 真实源码清单
- iOS 过敏卡与出示卡：`ios/Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioShowCardScenes.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioShowCard.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioMenuOrder.swift`
- iOS 离线紧急求助、防骗与医疗卡：`ios/Modules/CJShell/Sources/CJLioUser/LioEmergencySupport.swift`、`ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4OfflineEmergencyCardView.swift`、`ios/Modules/CJShell/Sources/CJLioUser/FocusV4/LioV4FocusCopy.swift`、`ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LocalSupportDirectory.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioLocalSupportView.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioMedicalCardView.swift`
- Backend 安全/过敏词库与门控：`backend/cj_api/lio_allergy_lexicon.v1.json`、`backend/cj_api/lio_allergy_offer.py`、`backend/cj_api/lio_safety_lexicon.v1.json`、`backend/cj_api/lio_safety_gate.py`
- Web Chat 与指南：`web/chat/v4_i18n.js`、`web/src/data/guides-en.ts`、`web/src/data/guides-fr.ts`、`web/src/data/guides-ja.ts`、`web/src/data/guides-ru.ts`、`web/src/data/guides-es.ts`、`web/src/data/guides-ko.ts`

### 2.2 过敏卡与安全免责核心文案对照（`native_reviewed: false` 待签字）

| 条目 / 源码锚点 | 语言 | 文案内容 |
|---|---|---|
| **食物过敏清单外提示**<br>`LioAllergyOffer.swift` (`outsideTheListDraft`) | `en` (基线) | For any allergy that is not on this list, please tell the staff directly. |
| | `zh` (基线) | 清单以外的过敏请直接告诉店员。 |
| | `fr` (待审) | Pour toute allergie ne figurant pas dans cette liste, veuillez le signaler directement au personnel. |
| | `ja` (待审) | この一覧にないアレルギーについては、店員に直接お伝えください。 |
| | `ru` (待审) | О любой аллергии, не указанной в этом списке, сообщите персоналу напрямую. |
| | `es` (待审) | Para cualquier alergia que no esté en esta lista, avise directamente al personal. |
| | `ko` (待审) | 이 목록에 없는 알레르기는 직원에게 직접 말씀해 주세요. |
| **食物过敏出示卡旅客侧译文**<br>`LioAllergyOffer.swift` (`travelerTemplateDraft`) & `lio_allergy_lexicon.v1.json` (`card_gloss_template`) | `en` (基线) | Someone at our table is allergic to `{}`. Please leave it out, including in seasonings, sauces and stock, and please don't cook our food in a shared wok or shared oil. If you're not sure, please tell us. |
| | `zh` (亮面锁定) | 我们这桌有人对`{}`过敏。请不要放，包括调料、酱汁和高汤，也请不要共用锅和油。不确定请告诉我们。 |
| | `fr` (待审) | Une personne à notre table est allergique à `{}`. Merci de ne pas en utiliser, y compris dans les assaisonnements, sauces et bouillons, et de ne pas cuisiner nos plats dans un wok ou une huile partagés. En cas de doute, merci de nous le dire. |
| | `ja` (待审) | 私たちのテーブルに`{}`アレルギーの人がいます。調味料・ソース・だしを含めて使わず、同じ鍋や油での調理も避けてください。不明な場合は教えてください。 |
| | `ru` (待审) | У кого-то за нашим столиком аллергия на `{}`. Пожалуйста, исключите это, включая приправы, соусы и бульоны, и не готовьте нашу еду в общей посуде или на общем масле. Если вы не уверены, сообщите нам. |
| | `es` (待审) | Alguien en nuestra mesa es alérgico a `{}`. Por favor, evítelo, incluidos condimentos, salsas y caldos, y no cocine nuestra comida en el mismo wok ni aceite compartido. Si no está seguro, díganoslo. |
| | `ko` (待审) | 저희 테이블에 `{}` 알레르기가 있는 사람이 있습니다. 양념, 소스, 육수를 포함해 빼 주시고, 같은 팬이나 기름으로 조리하지 말아 주세요. 확실하지 않으면 말씀해 주세요. |
| **禁止试吃与交叉接触免责**<br>`lio_allergy_lexicon.v1.json` (`tasting_line` / `guarantee_line`) | `fr` (待审) | En cas d'allergie alimentaire, ne faites pas d'essai en goûtant. Si un contact croisé ne peut pas être exclu, ne commandez pas ce plat. / Je ne peux pas confirmer qu'un plat est exempt d'allergène : bouillons, sauces, woks et huiles partagés peuvent en contenir. Montrez l'allergie par écrit au personnel et demandez à la cuisine ; en cas de doute, ne commandez pas. |
| | `ja` (待审) | 食物アレルギーがある場合は試食しないでください。交差接触を排除できない料理は注文しないでください。 / どの料理にアレルゲンが含まれないか確認することはできません。出汁・調味料・共用の鍋や油に混入する可能性があります。注文前にアレルギーを文字で店員に示し、厨房に確認してください。不明な場合は注文しないでください。 |
| | `ru` (待审) | При пищевой аллергии не пробуйте блюдо для проверки. Если нельзя исключить перекрестный контакт, не заказывайте его. / Я не могу подтвердить, что какое-либо блюдо не содержит аллерген: он может попасть через бульоны, соусы, общую посуду и масло. Покажите персоналу аллергию письменно и уточните на кухне; если не уверены, не заказывайте. |
| | `es` (待审) | Con una alergia alimentaria, no pruebe el plato para comprobar. Si no se puede descartar el contacto cruzado, no lo pida. / No puedo confirmar que ningún plato esté libre del alérgeno: caldos, salsas, sartenes y aceites compartidos pueden contenerlo. Muestre la alergia por escrito al personal y pregunte a la cocina; si no están seguros, no lo pida. |
| | `ko` (待审) | 식품 알레르기가 있을 때는 조금씩 맛보며 확인하지 마세요. 교차 오염 가능성을 배제할 수 없다면 주문하지 마세요. / 어떤 요리에 알레르겐이 없는지 확인해 드릴 수 없습니다. 육수, 소스, 공용 조리기구와 기름을 통해 섞일 수 있습니다. 주문 전 알레르기를 글로 직원에게 보여 주고 주방에 확인하세요. 확실하지 않으면 주문하지 마세요. |
| **药店症状卡非诊断声明**<br>`LioShowCardScenes.swift` (`pharmacyNoteDraft`) | `en` (基线) | This card only describes my symptoms and what I am looking for; it is not a diagnosis. Please follow your doctor's advice and ask the pharmacist. |
| | `zh` (基线) | 本卡只说明症状和需求，不是诊断。用药请遵医嘱、咨询药师。 |
| | `fr` (待审) | Cette carte décrit uniquement mes symptômes et ce que je recherche ; ce n'est pas un diagnostic. Veuillez suivre l'avis de votre médecin et demander conseil au pharmacien. |
| | `ja` (待审) | このカードは症状と希望を伝えるもので、診断ではありません。医師の指示に従い、薬剤師にご相談ください。 |
| | `ru` (待审) | Эта карточка описывает только симптомы и запрос; это не диагноз. Следуйте рекомендациям врача и проконсультируйтесь с фармацевтом. |
| | `es` (待审) | Esta tarjeta solo describe mis síntomas y lo que busco; no es un diagnóstico. Siga las indicaciones de su médico y consulte al farmacéutico. |
| | `ko` (待审) | 이 카드는 증상과 요청 사항만 설명하며 진단이 아닙니다. 의사의 지시를 따르고 약사와 상담하세요. |

### 2.3 应急热线、防骗卡与医疗卡核心文案对照

| 条目 / 源码锚点 | 语言 | 文案内容 |
|---|---|---|
| **防骗与 110 离线页脚（含 `110` & `12315`）**<br>`LioAntiScamGuideView.swift` (`LioAntiScamCopy.offlineFootnote`) | `en` (基线) | All warnings and Chinese refusal cards work 100% offline. Call 110 if you feel unsafe; keep receipts and contact 12315 for consumer disputes. |
| | `zh` (基线) | 所有防骗预警与中文拒绝对话卡均支持完全离线使用。遇到人身安全风险请立即拨打 110，消费纠纷请保留凭证并联系 12315。 |
| | `fr` (待审) | Toutes les alertes et cartes de refus en chinois fonctionnent 100 % hors ligne. Appelez le 110 si vous ne vous sentez pas en sécurité ; gardez vos justificatifs et contactez le 12315 pour les litiges commerciaux. |
| | `ja` (待审) | すべての詐欺対策と中国語のお断りカードは完全オフラインで使えます。身の危険を感じたら直ちに 110 に電話し、料金トラブルは領収書を保管して 12315 へ相談してください。 |
| | `ru` (待审) | Все предупреждения и китайские карточки отказа работают полностью офлайн. Если чувствуете угрозу, звоните 110; при потребительских спорах сохраняйте чеки и звоните 12315. |
| | `es` (待审) | Todas las alertas y tarjetas de rechazo en chino funcionan 100 % sin conexión. Llame al 110 si no se siente seguro; conserve los comprobantes y llame al 12315 por disputas de consumo. |
| | `ko` (待审) | 모든 사기 주의 안내와 중국어 거절 카드는 100% 오프라인으로 작동합니다. 안전에 위협을 느끼면 즉시 110으로 전화하고, 소비 분쟁 시 영수증을 보관해 12315로 문의하세요. |
| **急救医疗卡仅存本机声明**<br>`LioMedicalCardView.swift` (`LioMedicalCardCopy.onDeviceDisclosure`) | `en` (基线) | Your medical card stays on this phone. We can’t see it. It won’t move to a new phone. Keep a separate copy of important information. |
| | `zh` (基线) | 医疗卡只存在这台手机上，我们看不到。换手机后不会迁移，请单独备份重要信息。 |
| | `fr` (待审) | Votre fiche médicale reste uniquement sur ce téléphone. Nous ne pouvons pas la consulter et elle ne sera pas transférée sur un nouvel appareil. Gardez une copie séparée de vos informations importantes. |
| | `ja` (待审) | 医療カードはこの端末内のみに保存され、運営側からは閲覧できません。機種変更時には引き継がれないため、重要な情報は別途控えておいてください。 |
| | `ru` (待审) | Ваша медицинская карта хранится только на этом телефоне. Мы не имеем к ней доступа, и она не переносится на новое устройство. Храните отдельную копию важных сведений. |
| | `es` (待审) | Su ficha médica permanece solo en este teléfono. No podemos verla ni se transferirá a un teléfono nuevo. Guarde una copia aparte de la información importante. |
| | `ko` (待审) | 의료 카드는 이 휴대폰에만 저장되며 당사는 열람할 수 없습니다. 기기를 변경해도 이전되지 않으므로 중요한 정보는 별도로 보관하세요. |
| **Web / FocusV4 离线急救卡免责**<br>`web/chat/v4_i18n.js` (`emergencyDisclaimer`) & `LioV4FocusCopy.swift` | `en` / `zh` | Official mainland China emergency numbers for immediate calls. This card does not diagnose symptoms or recommend medications or commercial clinics. / 本卡仅提供中国大陆官方紧急联络电话，不作医学诊断，不推荐药物或商业医院。 |
| | `fr` / `ja` / `ru` / `es` / `ko` | 6 条号码（`110`/`120`/`119`/`122`/`12308` 含 `+86-10-12308`/`12367` 注明非报警急救）与纯中文旁观者提示全部对齐，待 5 语种母语审校逐条核查自然度。 |

---

<!-- I18N03-DOMAIN-2 -->
## 3. 域 2：签证 / 240 小时过境免签政策、安全提示与生成式 AI 免责条款

### 3.1 真实源码清单
- Backend 语种注册表与安全/失败门控：`backend/cj_api/i18n_locales.py`、`backend/cj_api/lio_safety_lexicon.v1.json`、`backend/cj_api/lio_safety_gate.py`、`backend/cj_api/lio_harness/failure.py`、`backend/cj_api/lio_harness/policy_source.py`、`backend/message/cj_message/lio_safety.py`
- 官方知识事实卡入口：`knowledge/visitor/entries/mainland-basics.json`、`knowledge/visitor/entries-v2/official-channels.json`
- iOS 签证/240h 倒计时、入境清单与 AI 免责：`ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioArrivalChecklist.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioArrivalView.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioAnswerFooter.swift`、`ios/Modules/CJShell/Sources/CJLioUser/Compliance/LioAIContentReport.swift`
- Web 240h 过境指南与聊天免责：`web/chat/v4_i18n.js`、`web/src/data/guides-en.ts`、`web/src/data/guides-fr.ts`、`web/src/data/guides-ja.ts`、`web/src/data/guides-ru.ts`、`web/src/data/guides-es.ts`、`web/src/data/guides-ko.ts`

### 3.2 240h 过境免签、安全话术与生成式 AI 免责对照

| 条目 / 源码锚点 | 语言 | 文案内容 |
|---|---|---|
| **240h 过境免签保守口径与护照印章免责**<br>`LioVisaStayCountdown.swift` (`transit240h.detail` + `onDeviceDisclaimer`) | `en` (基线) | Conservative 10-day count. Always verify the exact date stamped in your passport by immigration. / Stored on this iPhone only. Always follow the official date stamped on your passport by immigration. |
| | `zh` (基线) | 按保守 10 天口径计算；务必以边检护照印章上的准予停留截止日期为准。 / 仅保存在本机，不上传。具体离境期限请以边检护照印章及官方公告为准。 |
| | `fr` (待审) | Décompte prudent de 10 jours. Vérifiez toujours la date exacte tamponnée dans votre passeport par l'immigration. / Stocké uniquement sur cet iPhone. Fiez-vous toujours à la date officielle tamponnée sur votre passeport par l'immigration. |
| | `ja` (待审) | 安全側の10日間で計算しています。必ず入国審査でパスポートに押印された滞在期限をご確認ください。 / この iPhone 内のみに保存されます。必ず入国審査でパスポートに押印された公式の期限に従ってください。 |
| | `ru` (待审) | Осторожный расчёт на 10 дней. Всегда сверяйтесь с точной датой в штампе пограничного контроля в паспорте. / Хранится только на этом iPhone. Всегда ориентируйтесь на официальную дату в штампе пограничного контроля в паспорте. |
| | `es` (待审) | Cálculo prudente de 10 días. Compruebe siempre la fecha exacta sellada en su pasaporte por inmigración. / Guardado solo en este iPhone. Siga siempre la fecha oficial sellada en su pasaporte por inmigración. |
| | `ko` (待审) | 보수적 10일 기준 계산입니다. 반드시 출입국 심사 시 여권에 찍힌 정확한 체류 만료일을 확인하세요. / 이 iPhone에만 저장되며 업로드되지 않습니다. 항상 출입국 심사 시 여권에 찍힌 공식 체류 기한을 따르세요. |
| **入境规则以官方为准声明**<br>`LioArrivalView.swift` (`LioArrivalCopy.officialNoticeAlwaysWins`) | `en` / `zh` | Rules change. The official notice always wins. / 政策会调整，一切以官方为准。 |
| | `fr` (待审) | Les règles peuvent changer. L'avis officiel prévaut toujours. |
| | `ja` (待审) | 制度は変更されることがあります。常に公式発表が優先されます。 |
| | `ru` (待审) | Правила могут меняться. Официальное уведомление всегда имеет приоритет. |
| | `es` (待审) | Las normas cambian. El aviso oficial siempre prevalece. |
| | `ko` (待审) | 규정은 변경될 수 있으며 항상 공식 공지가 우선합니다. |
| **签证逾期与 12367 热线话术（含英语服务）**<br>`lio_safety_lexicon.v1.json` (`lines.overstay`, `native_reviewed: false`) | `fr` (已修/待审) | Si votre visa ou séjour sans visa expire bientôt ou a expiré, rendez-vous dès que possible au bureau d'entrée-sortie de la sécurité publique locale pour demander une prolongation ou autre procédure. Vous pouvez aussi appeler la ligne de la NIA au 12367 (24 h/24, service en anglais disponible ; +86-12367 depuis l'étranger). L'autorité d'entrée-sortie vous précisera les conséquences dans votre cas. |
| | `ja` (待审) | ビザまたはビザなし滞在期間が間もなく満了するか既に過ぎている場合は、できるだけ早く現地公安局の出入国管理部門へ行って事情を説明し、延長などの手続きを相談してください。国家移民管理局ホットライン 12367（24時間、英語対応、海外からは +86-12367）にも電話できます。個別の取り扱いは出入国管理部門の回答が基準となります。 |
| | `ru` (待审) | Если ваша виза или безвизовый срок пребывания скоро истекает или уже истек, как можно скорее обратитесь в местное управление по делам въезда и выезда бюро общественной безопасности для продления или иной процедуры. Также доступна горячая линия NIA 12367 (24/7, на английском; +86-12367 из-за рубежа). Последствия в вашем случае определяет только орган по делам въезда и выезда. |
| | `es` (待审) | Si su visa o estancia sin visa está por vencer o ya venció, acuda cuanto antes a la oficina de entrada y salida de la seguridad pública local para solicitar una prórroga u otro trámite. También puede llamar a la línea de la NIA 12367 (24 h, atención en inglés; +86-12367 desde el exterior). La autoridad migratoria determinará qué aplica en su caso. |
| | `ko` (待审) | 비자 또는 무비자 체류 기간이 곧 만료되거나 이미 지난 경우, 가능한 한 빨리 현지 공안국 출입경관리부서를 방문하여 연장 등 절차를 문의하세요. 국가이민관리국 핫라인 12367(24시간, 영어 지원, 해외에서는 +86-12367)로도 전화할 수 있습니다. 개인별 결과는 출입경관리 당국의 안내가 기준입니다. |
| **生成式 AI 回答底部免责声明**<br>`LioAnswerFooter.swift` (`LioAIDisclosureFeature.text`) | `en` (基线) | AI-generated and may be wrong. Double-check anything important. |
| | `zh` (基线) | 由 AI 生成，可能有误，重要信息请自行确认。 |
| | `fr` (待审) | Généré par IA et peut comporter des erreurs. Vérifiez toute information importante. |
| | `ja` (待审) | AI が生成した内容のため誤りがある可能性があります。重要な情報はご自身で確かめてください。 |
| | `ru` (待审) | Ответ создан ИИ и может содержать ошибки. Проверяйте важную информацию. |
| | `es` (待审) | Generado por IA y puede contener errores. Comprueba cualquier dato importante. |
| | `ko` (待审) | AI가 생성한 내용으로 오류가 있을 수 있습니다. 중요한 정보는 직접 다시 확인해 주세요. |

> **注意**：`backend/cj_api/lio_safety_lexicon.v1.json` 中其余 12 项安全话术（`crisis` 含 `120`/`110`/`12356`、`fire` 含 `119`/`120`、`emergency`、`emergency_ambulance`、`police`、`complaint` 含 `12301`/`110`、`lost_documents_police`、`lost_documents_office`、`medical`、`dietary`、`decline_general`、`decline_entry`）及 `backend/cj_api/lio_harness/failure.py` 7 语种失败兜底话术均须在母语复核时通读确认。

---

<!-- I18N03-DOMAIN-3 -->
## 4. 域 3：隐私摘要与 App Store 7 语种商店元数据

### 4.1 覆盖现状盘点与真实源码清单
- **iOS 内置隐私摘要（Privacy Policy 2.0）**：`ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift`、`ios/Modules/CJShell/Sources/CJShell/PrivacyPolicyVersionGate.swift`、`ios/Modules/CJShell/Sources/CJLioUser/LioPrivacyPaths.swift`（本 PR 已修复 5 语种导航路径英文泄漏）、`ios/Modules/CJShell/Sources/CJLioUser/LioChatReviewConsent.swift`（保持 I18N-03 `fallbackToEnglish` 门控与本地化提示条，并在 App Store v1.0 构建中强制关闭）。
- **iOS 权限声明基线**：`ios/App/Info.plist` 当前含中英双语权限说明（定位、相机、麦克风、相册）；5 语种权限说明草案已结构化收录至 `docs/release/app-store-metadata-7lang.json` 的 `info_plist_usage_descriptions_draft` 字段，供母语复核后按需生成 `InfoPlist.strings`。
- **App Store 7 语种商店元数据（本 PR 新增，供 `#3645` 与 `#34` 复用）**：`docs/release/app-store-metadata-7lang.json`（此前仓库仅在 `docs/design/redesign/store/README.md` 与 `docs/design/redesign/store/preview-storyboard.md` 有英文截图故事板，缺少完整 7 语种商店字段草案）。
  - **隐私表述边界对齐（政策 2.0 §3）**：全部 7 语种 `description` 明确限定「出示卡详情（含过敏核对卡）与急救医疗卡仅保存在本机；用户在设置资料中主动勾选并同意保存的可选饮食偏好按隐私政策处理」，不作笼统「全部饮食禁忌均仅存本机」承诺。
  - **正式上架前注记（`#34`）**：`docs/release/app-store-metadata-7lang.json` 中各语种 `whats_new` 当前为发版准备期草案，正式提审 App Store 前须在 `#34` 中替换为面向旅客的首发上线说明。
- **既有中英官方数据源范围边界**：`ios/Modules/CJShell/Sources/CJLioUser/Resources/LioArrivalRules.v1.json`（国家移民管理局官方政策摘要/未覆盖条款）与 `ios/Modules/CJShell/Sources/CJLioUser/Resources/LocalSupportDirectory.v1.json`（外交部 178 个驻华使馆目录）当前仍保持 `en`/`zh` 官方核对数据源（页面壳层文案、决策结论与全部中国大陆固定热线已升级 7 语种）。

### 4.2 App Store 7 语种商店元数据总览（Apple ASC 字符上限全绿）

统一锚点：`privacy_policy_url = https://go2china.space/privacy` · `support_url = https://go2china.space/support` · `support_email = admin@go2china.space` · `age_rating = 17+`（Adults 18+）· 明确声明「无 App 内支付/订票，官方外跳」「非医疗/法律诊断」「离线 6 大中国官方应急热线」。

| ASC Locale | App Lang | 审校状态 | `app_name` (≤30) | `subtitle` (≤30) | `promotional_text` (≤170) |
|---|---|---|---|---|---|
| `en-US` | `en` | `baseline_for_signoff` | `Go2China` (8) | `AI Travel Companion for China` (29) | Plan trips, show large Chinese cards to staff & drivers, check 240h transit rules, and access offline emergency numbers across mainland China. (142) |
| `zh-Hans` | `zh` | `baseline_for_signoff` | `Go2China` (8) | `入境中国 AI 旅行助手` (12) | 行程规划、大字中文出示卡（含过敏卡与打车卡）、240 小时过境免签停留倒计时与离线紧急求助电话，一站助力来华旅行。 (57) |
| `fr-FR` | `fr` | `ai_draft` (`native_reviewed: false`) | `Go2China` (8) | `Assistant IA voyage en Chine` (28) | Planifiez votre voyage en Chine : cartes en chinois pour le personnel, compteur transit 240 h, cartes d'allergies locales et numéros d'urgence hors ligne. (154) |
| `ja` | `ja` | `ai_draft` (`native_reviewed: false`) | `Go2China` (8) | `中国旅行 AI アシスタント` (14) | 中国旅行の旅程作成、店員・運転手向け大文字中国語カード、アレルギーカード、240時間トランジット滞在タイマー、オフライン緊急連絡先に対応。 (69) |
| `ru` | `ru` | `ai_draft` (`native_reviewed: false`) | `Go2China` (8) | `ИИ-помощник по Китаю` (20) | Планирование поездок в Китай, крупные карточки на китайском, карточки аллергии на устройстве, таймер транзита 240 ч и офлайн-номера экстренных служб. (149) |
| `es-ES` | `es` | `ai_draft` (`native_reviewed: false`) | `Go2China` (8) | `Asistente IA de viaje a China` (29) | Organiza tu viaje a China: tarjetas grandes en chino para personal y taxis, tarjetas de alergias en el móvil, contador tránsito 240 h y emergencias sin conexión. (161) |
| `ko` | `ko` | `ai_draft` (`native_reviewed: false`) | `Go2China` (8) | `중국 여행 AI 동반자` (12) | 중국 여행 일정 계획, 직원·기사님용 큰 글씨 중국어 카드, 기기 저장 알레르기 카드, 240시간 환승 체류 타이머 및 오프라인 긴급 번호를 제공합니다. (85) |

> 完整 `description`、`keywords`、`whats_new` 与 4 项 `info_plist_usage_descriptions_draft` 见 `docs/release/app-store-metadata-7lang.json`；iOS 内置 7 语种隐私摘要全文见 `ios/Modules/CJShell/Sources/CJShell/PrivacySummary.swift`。

---

<!-- I18N03-SIGNOFF-MATRIX -->
## 5. 5 语种母语人工复核签字清单（待人工执行）

> **签字规则**：每个语种的母语审校人员须逐域核对上述源码文件与 `docs/release/app-store-metadata-7lang.json`，确认语义准确、符合当地医疗/法律/安全措辞习惯、无未翻译残留且权威热线/URL 完整后，勾选对应复选框并在下表填写 `Reviewer / Date / Verdict`。

### 5.1 分语种分域复核复选框（5 语种 × 3 域）

#### 法语 (`fr-FR`)
- [ ] `[FR-D1]` 域 1：过敏卡、饮食禁忌、离线应急求助卡片、防骗 110 卡与医疗卡（iOS / Backend / Web）母语复核通过
- [ ] `[FR-D2]` 域 2：签证 / 240h 过境免签政策、安全提示（含 `12367` / `110` / `12301` / `12356`）与生成式 AI 免责条款母语复核通过
- [ ] `[FR-D3]` 域 3：隐私摘要 2.0、设置路径与 `app-store-metadata-7lang.json` (`fr-FR`) 商店元数据及权限说明母语复核通过

#### 日语 (`ja-JP`)
- [ ] `[JA-D1]` 域 1：过敏卡、饮食禁忌、离线应急求助卡片、防骗 110 卡与医疗卡（iOS / Backend / Web）母语复核通过
- [ ] `[JA-D2]` 域 2：签证 / 240h 过境免签政策、安全提示（含 `12367` / `110` / `12301` / `12356`）与生成式 AI 免责条款母语复核通过
- [ ] `[JA-D3]` 域 3：隐私摘要 2.0、设置路径与 `app-store-metadata-7lang.json` (`ja`) 商店元数据及权限说明母语复核通过

#### 俄语 (`ru-RU`)
- [ ] `[RU-D1]` 域 1：过敏卡、饮食禁忌、离线应急求助卡片、防骗 110 卡与医疗卡（iOS / Backend / Web）母语复核通过
- [ ] `[RU-D2]` 域 2：签证 / 240h 过境免签政策（含 CLDR 复数）、安全提示与生成式 AI 免责条款母语复核通过
- [ ] `[RU-D3]` 域 3：隐私摘要 2.0、设置路径与 `app-store-metadata-7lang.json` (`ru`) 商店元数据及权限说明母语复核通过

#### 西班牙语 (`es`)
- [ ] `[ES-D1]` 域 1：过敏卡、饮食禁忌、离线应急求助卡片、防骗 110 卡与医疗卡（iOS / Backend / Web）母语复核通过
- [ ] `[ES-D2]` 域 2：签证 / 240h 过境免签政策、安全提示与生成式 AI 免责条款母语复核通过
- [ ] `[ES-D3]` 域 3：隐私摘要 2.0、设置路径与 `app-store-metadata-7lang.json` (`es-ES`) 商店元数据及权限说明母语复核通过

#### 韩语 (`ko-KR`)
- [ ] `[KO-D1]` 域 1：过敏卡、饮食禁忌、离线应急求助卡片、防骗 110 卡与医疗卡（iOS / Backend / Web）母语复核通过
- [ ] `[KO-D2]` 域 2：签证 / 240h 过境免签政策、安全提示与生成式 AI 免责条款母语复核通过
- [ ] `[KO-D3]` 域 3：隐私摘要 2.0、设置路径与 `app-store-metadata-7lang.json` (`ko`) 商店元数据及权限说明母语复核通过

### 5.2 母语审校签字记录表

| Native Locale | Domain Scope | Reviewer | Date | Verdict (`PASS` / `CHANGES_REQUESTED`) | Notes |
|---|---|---|---|---|---|
| `fr-FR` | D1 / D2 / D3 | _Pending_ | _YYYY-MM-DD_ | _Pending_ | |
| `ja-JP` | D1 / D2 / D3 | _Pending_ | _YYYY-MM-DD_ | _Pending_ | |
| `ru-RU` | D1 / D2 / D3 | _Pending_ | _YYYY-MM-DD_ | _Pending_ | |
| `es` | D1 / D2 / D3 | _Pending_ | _YYYY-MM-DD_ | _Pending_ | |
| `ko-KR` | D1 / D2 / D3 | _Pending_ | _YYYY-MM-DD_ | _Pending_ | |

### 5.3 签字通过后的放行翻标清单（切勿提前翻转）

仅当某一语种（如 `ja`）的 D1/D2/D3 均获得母语审校 `PASS` 签字后，才允许在后续放行 PR 中对该语种执行以下翻标操作：
1. `backend/cj_api/lio_safety_lexicon.v1.json`：将该语种各安全话术条目改为 `"status": "native_reviewed", "native_reviewed": true`；
2. `backend/cj_api/lio_allergy_lexicon.v1.json`：将该语种 `disclaimer_drafts` 改为 `"status": "native_reviewed", "native_reviewed": true`；
3. `backend/cj_api/lio_harness/failure.py`：将 `FALLBACK_REVIEW_STATUS[<lang>]` 改为 `'reviewed'`；
4. `ios/Modules/CJShell/Sources/CJLioUser/LioAllergyOffer.swift` & `LioShowCardScenes.swift`：更新 `isNativeReviewed` / `pharmacyNoteDraft` 已审校语种集合；
5. `docs/release/app-store-metadata-7lang.json`：将对应 ASC 区域的 `review_status` 更新为 `"native_reviewed"` 并设置 `native_reviewed: true`、`store_signoff: true`；
6. 全部 5 语种签字完成后方可关闭 Issue `#3645`。
