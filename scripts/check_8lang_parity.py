#!/usr/bin/env python3
"""Permanent CI 8-language parity & zero-untranslated gate (Refs #3645 / B110-7).

Verifies full-stack parity across all 8 runtime languages:
  zh-Hans (zh) / en / fr-FR (fr) / ja-JP (ja) / ru-RU (ru) / es / ko-KR (ko) / de-DE (de)
plus preservation of Arabic (`ar`) acquisition support on `web/`.

Usage:
  python3 scripts/check_8lang_parity.py
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_BACKEND_LOCALES = ("zh", "en", "fr", "ja", "ru", "es", "ko", "de")
SIDECAR_LANGS = ("fr", "ja", "ru", "es", "ko", "de")
IOS_LPROJ_DIRS = ("en", "zh-Hans", "fr", "ja", "ru", "es", "ko", "de")
WEB_LOCALES_WITH_AR = ("en", "zh", "ja", "ko", "fr", "es", "ru", "de", "ar")

REQUIRED_BACKEND_DE_MODULES = (
    "backend/cj_api/i18n_locales.py",
    "backend/cj_api/lio_harness/decision.py",
    "backend/cj_api/lio_harness/cards.py",
    "backend/cj_api/lio_harness/trip_edit.py",
    "backend/cj_api/lio_v4/answer_block_v2.py",
    "backend/cj_api/lio_v4_geo.py",
    "backend/cj_api/lio_safety_gate.py",
    "backend/cj_api/lio_allergy_offer.py",
    "backend/cj_api/lio_allergy_card.py",
    "backend/cj_api/taxi_tools.py",
    "backend/cj_api/translation.py",
    "backend/cj_api/lio_dialogue_routes.py",
    "backend/cj_api/lio_memory_mask.py",
    "backend/cj_api/commerce/readiness.py",
    "backend/cj_api/commerce/sourcing_pro.py",
    "backend/cj_api/living_os.py",
    "backend/feasibility/cj_feasibility/residence_183.py",
    "backend/auth/cj_auth/verification_email_templates.py",
)

REQUIRED_BACKEND_DE_INTENT_MARKERS = ("reiseplan", "u-bahn", "bezahlen", "speisekarte", "wetter")

REQUIRED_BACKEND_LEXICONS = (
    "backend/cj_api/lio_safety_lexicon.v1.json",
    "backend/cj_api/lio_allergy_lexicon.v1.json",
    "backend/cj_api/sensitive_lexicon.v1.json",
)

# Swept core iOS Swift files that must NEVER regress to binary `language.text(en, zh)` / `l.text(en, zh)`.
SWEPT_CORE_IOS_FILES = (
    "ios/App/DemoBetaApp.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioNamingCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioChatHomeView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioAskLioBar.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioChatActionCard.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioChatHomeLion.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioChatTripCard.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioHarnessStatusPill.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioScrollToBottomPill.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioStatusCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioThinkingCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioWakeCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioWakeCeremonyView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioToolSuggestionRow.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioAnswerPlaceCards.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioArrivalInviteCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioTripCanvasCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioTripHeroCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Redesign/LioTripNowCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioToolCatalog.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioToolRegistry.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioToolsView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioAnswerBlockV2Registry.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioAnswerBlockV2Views.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioHome.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioSignInScreen.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioFormalSignIn.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioSignInA.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioConsentCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioLocationConsentCopy.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioESIMStore.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioESIMStoreView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioInAppSafariSheet.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioAntiScamGuideView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Commerce/LioVisaStayCountdown.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioPaymentGuide.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/MyCards/LioMyCardsStore.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/MyCards/LioMyCardsView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Trips/LioTripPlanEPassCard.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Trips/LioTripHomeTabs.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Trips/LioLiveJourneyHeroCard.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Sourcing/LioSourcingModels.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Sourcing/LioSourcingVaultStore.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Sourcing/LioSourcingCatalog.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Sourcing/LioSourcingProView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Living/LioLivingModels.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Living/LioLivingData.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/Living/LioLivingView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/LioMeView.swift",
    "ios/Modules/CJShell/Sources/CJLioUser/WalletKit/LioRouteReelExporter.swift",
    "ios/Modules/CJShell/Sources/CJShell/AccountDeletionView.swift",
    "ios/Modules/CJShell/Sources/CJShell/AccountCleanupContainerHost.swift",
    "ios/Modules/CJShell/Sources/CJShell/LioMemoryDeletionView.swift",
    "ios/Modules/CJShell/Sources/CJShell/LioPublicNotice.swift",
    "ios/Modules/CJShell/Sources/CJShell/LioRecordedTripMap.swift",
    "ios/Modules/CJShell/Sources/CJShell/LioSavedMemoryView.swift",
)

# Frozen allowlist of legacy M1-M4 foundation/dev probe views under `ios/Modules/CJShell/Sources/CJShell/`.
# Every production Account/Privacy/Lio surface and every newly added file in `CJShell/` MUST have zero `.text(en, zh)`.
CJSHELL_LEGACY_FOUNDATION_ALLOWLIST = frozenset({
    "AccountView.swift",
    "AssistantShell.swift",
    "DemoV2ConversationView.swift",
    "DevelopmentAccountView.swift",
    "FeasibilityHostView.swift",
    "FeedbackContainerView.swift",
    "HelpView.swift",
    "LocalRecoveryList.swift",
    "ManualPreviewContainerView.swift",
    "ManualTripForm.swift",
    "MemoryCandidateContainerView.swift",
    "MemoryCandidateConversationBubble.swift",
    "MemoryContainerViews.swift",
    "MemoryHistoryContainerView.swift",
    "MemoryManagementHostViews.swift",
    "MemoryShell.swift",
    "MessageRecoveryStatus.swift",
    "NeedsContainerView.swift",
    "NeedsPlanningView.swift",
    "OfflineTripView.swift",
    "OriginalUsageContainerView.swift",
    "PluginPlaceholder.swift",
    "RunContainerView.swift",
    "ScopedCandidateView.swift",
    "ScopedDisplayView.swift",
    "ScopedMessageChoiceView.swift",
    "ServerHistoryView.swift",
    "ShellView.swift",
    "StructuredTripViews.swift",
    "TravelSelectionView.swift",
    "TripDiscussionChoiceView.swift",
    "TripPlaceMapView.swift",
    "TripShell.swift",
    "TripTimelineView.swift",
    "TypedMemoryCollectionView.swift",
    "UsageContainerView.swift",
})

BINARY_TEXT_CALL_RE = re.compile(r"\b(?:language|lang|appLanguage|uiLanguage|l)\.text\s*\(")
ESIM_FORBIDDEN_RE = re.compile(
    r"(?:翻墙|梯子|科学上网|防火长城|绕过墙|bypass\s+gfw|great\s+firewall|\bvpn\b|circumvent|"
    r"contourner\s+le\s+pare-feu|обойти\s+блокировк|обход\s+блокировок|umgehen\s+der\s+firewall|"
    r"firewall\s+umgehen|壁を越え|방화벽\s*우회|data\s+routing\s+region)",
    re.IGNORECASE,
)

# Zero backend AST German exemptions remain after B111-B completed `backend/cj_api/commerce/readiness.py`.
BACKEND_AST_DE_ALLOWLIST_PREFIXES: tuple[str, ...] = ()
FIVE_NON_ZH_EN = frozenset(("fr", "ja", "ru", "es", "ko"))


def scan_binary_text_leaks(source: str) -> list[tuple[int, str]]:
    """Return (line_number, stripped_line) for non-DEBUG binary `language.text(` / `l.text(` calls."""
    leaks: list[tuple[int, str]] = []
    debug_depth = 0
    for idx, line in enumerate(source.splitlines(), start=1):
        trimmed = line.strip()
        if trimmed.startswith("#if DEBUG"):
            debug_depth += 1
            continue
        if debug_depth > 0:
            if trimmed.startswith("#if "):
                debug_depth += 1
            elif trimmed.startswith("#endif"):
                debug_depth -= 1
            continue
        if trimmed.startswith("//"):
            continue
        if BINARY_TEXT_CALL_RE.search(line):
            leaks.append((idx, trimmed))
    return leaks


def parse_strings_keys(content: str) -> dict[str, str]:
    """Parse Apple .strings key/value pairs."""
    pairs: dict[str, str] = {}
    for m in re.finditer(r'"([^"]+)"\s*=\s*"((?:\\.|[^"\\])*)"\s*;', content):
        pairs[m.group(1)] = m.group(2)
    return pairs


def scan_python_ast_missing_de(source: str, filename: str = "<string>") -> list[tuple[int, list[str]]]:
    """Return (lineno, matched_locales) for dict/set/tuple/list literals with >=4 of fr/ja/ru/es/ko lacking 'de'."""
    tree = ast.parse(source, filename=filename)
    findings: list[tuple[int, list[str]]] = []
    for node in ast.walk(tree):
        vals: set[str] | None = None
        if isinstance(node, ast.Dict):
            vals = {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        elif isinstance(node, (ast.Set, ast.Tuple, ast.List)):
            vals = {e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        if vals and len(vals & FIVE_NON_ZH_EN) >= 4 and "de" not in vals:
            findings.append((node.lineno, sorted(vals & FIVE_NON_ZH_EN)))
    return findings


def check_backend(root: Path) -> list[str]:
    errors: list[str] = []
    locales_file = root / "backend/cj_api/i18n_locales.py"
    if not locales_file.exists():
        return [f"Missing {locales_file.relative_to(root)}"]
    locales_src = locales_file.read_text(encoding="utf-8")
    expected_tuple = f"SUPPORTED_LOCALES = {EXPECTED_BACKEND_LOCALES!r}"
    if expected_tuple not in locales_src:
        errors.append(f"backend/cj_api/i18n_locales.py missing `{expected_tuple}`")
    if "'ar'" in locales_src or "'zh-Hant'" in locales_src:
        errors.append("backend/cj_api/i18n_locales.py must not include unsupported runtime locales ar/zh-Hant")

    for rel in REQUIRED_BACKEND_DE_MODULES:
        path = root / rel
        if not path.exists():
            errors.append(f"Missing backend module: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        if "'de'" not in text and '"de"' not in text:
            errors.append(f"Backend module missing explicit German ('de') support: {rel}")

    intents_path = root / "backend/cj_api/lio_harness/intents.py"
    if not intents_path.exists():
        errors.append("Missing backend/cj_api/lio_harness/intents.py")
    else:
        intents_src = intents_path.read_text(encoding="utf-8")
        for marker in REQUIRED_BACKEND_DE_INTENT_MARKERS:
            if marker not in intents_src:
                errors.append(f"backend/cj_api/lio_harness/intents.py missing German intent marker `{marker}`")

    for rel in REQUIRED_BACKEND_LEXICONS:
        path = root / rel
        if not path.exists():
            errors.append(f"Missing backend lexicon: {rel}")
            continue
        raw = path.read_text(encoding="utf-8")
        if '"de"' not in raw:
            errors.append(f"Backend lexicon missing German ('de') entries: {rel}")

    # Metro sidecars: 6 languages × 41 cities × 338 lines
    base_metro = root / "backend/cj_api/metro_lines.v1.json"
    if base_metro.exists():
        base_doc = json.loads(base_metro.read_text(encoding="utf-8"))
        expected_cities = set(base_doc.keys())
        expected_lines = {c: set(v["lines"].keys()) for c, v in base_doc.items()}
        for lang in SIDECAR_LANGS:
            sidecar_path = root / f"backend/cj_api/metro_lines_i18n.{lang}.v1.json"
            if not sidecar_path.exists():
                errors.append(f"Missing metro sidecar: {sidecar_path.relative_to(root)}")
                continue
            doc = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if doc.get("lang") != lang:
                errors.append(f"{sidecar_path.name}: lang={doc.get('lang')!r} != {lang!r}")
            cities = doc.get("cities", {})
            if set(cities.keys()) != expected_cities:
                errors.append(f"{sidecar_path.name}: city keys mismatch ({len(cities)} != {len(expected_cities)})")
                continue
            for city_id, city_obj in cities.items():
                lines = city_obj.get("lines", {})
                if set(lines.keys()) != expected_lines[city_id]:
                    errors.append(f"{sidecar_path.name}: line keys mismatch in city {city_id}")
                for k, v in lines.items():
                    if not isinstance(v, str) or not v.strip():
                        errors.append(f"{sidecar_path.name}: blank line name {city_id}.{k}")
    else:
        errors.append("Missing backend/cj_api/metro_lines.v1.json")

    # AST scan across all production backend/*.py modules for locale collections missing 'de'
    backend_dir = root / "backend"
    if backend_dir.exists():
        for py_file in sorted(backend_dir.rglob("*.py")):
            rel = py_file.relative_to(root).as_posix()
            if "/tests/" in rel or rel.endswith(("_tests.py", "_checks.py")):
                continue
            if any(rel.startswith(prefix) for prefix in BACKEND_AST_DE_ALLOWLIST_PREFIXES):
                continue
            for lineno, present in scan_python_ast_missing_de(py_file.read_text(encoding="utf-8"), filename=rel):
                errors.append(
                    f"Backend AST locale parity gap: {rel}:{lineno} has {present} (>=4 non-ZH/EN locales) without 'de'"
                )

    return errors


def check_ios(root: Path) -> list[str]:
    errors: list[str] = []

    # 1. LioLanguage + ShellState + LioLocalization unlock
    lio_lang = root / "ios/Modules/CJShell/Sources/CJLioUser/LiveActivity/LioLanguage.swift"
    if not lio_lang.exists() or 'case german = "de-DE"' not in lio_lang.read_text(encoding="utf-8"):
        errors.append("LioLanguage.swift missing `case german = \"de-DE\"`")

    shell_state = root / "ios/Modules/CJShell/Sources/CJShell/ShellState.swift"
    if not shell_state.exists() or "case german" not in shell_state.read_text(encoding="utf-8"):
        errors.append("ShellState.swift missing `case german`")

    lio_loc = root / "ios/Modules/CJShell/Sources/CJLioUser/LioLocalization.swift"
    if not lio_loc.exists():
        errors.append("Missing LioLocalization.swift")
    else:
        loc_src = lio_loc.read_text(encoding="utf-8")
        if "sevenLanguageEnabled: Bool = false" in loc_src:
            errors.append("LioLocalization.swift still has `sevenLanguageEnabled = false` hard lock")
        if "eightLanguageEnabled" not in loc_src:
            errors.append("LioLocalization.swift missing `eightLanguageEnabled` 8-language unlock")

    # 2. All 8 .lproj/InfoPlist.strings with matching permission keys
    en_plist_path = root / "ios/App/en.lproj/InfoPlist.strings"
    if not en_plist_path.exists():
        errors.append("Missing ios/App/en.lproj/InfoPlist.strings")
    else:
        en_keys = parse_strings_keys(en_plist_path.read_text(encoding="utf-8"))
        if len(en_keys) < 5:
            errors.append(f"ios/App/en.lproj/InfoPlist.strings has fewer than 5 permission keys ({len(en_keys)})")
        for loc in IOS_LPROJ_DIRS:
            path = root / f"ios/App/{loc}.lproj/InfoPlist.strings"
            if not path.exists():
                errors.append(f"Missing ios/App/{loc}.lproj/InfoPlist.strings")
                continue
            keys = parse_strings_keys(path.read_text(encoding="utf-8"))
            missing = sorted(set(en_keys.keys()) - set(keys.keys()))
            if missing:
                errors.append(f"ios/App/{loc}.lproj/InfoPlist.strings missing keys: {missing}")
            for k, v in keys.items():
                if not v.strip():
                    errors.append(f"ios/App/{loc}.lproj/InfoPlist.strings has empty value for {k}")
                elif loc not in ("en", "zh-Hans") and v == en_keys.get(k):
                    errors.append(f"ios/App/{loc}.lproj/InfoPlist.strings value for {k} copied verbatim from English")

    # 3. 6 place sidecars byte-synced & 100% aligned with bundled LioPlaces.v1.json
    base_places_path = root / "ios/Modules/CJShell/Sources/CJLioUser/Resources/LioPlaces.v1.json"
    if not base_places_path.exists():
        errors.append(f"Missing {base_places_path.relative_to(root)}")
        base_place_ids: set[str] = set()
    else:
        base_places_doc = json.loads(base_places_path.read_text(encoding="utf-8"))
        base_place_ids = {p["id"] for p in base_places_doc.get("places", [])}
        if len(base_place_ids) < 694:
            errors.append(f"LioPlaces.v1.json regressed below 694 places (found {len(base_place_ids)})")

    knowledge_dir = root / "knowledge/places/i18n"
    bundle_dir = root / "ios/Modules/CJShell/Sources/CJLioUser/Resources/I18n"
    for lang in SIDECAR_LANGS:
        fname = f"LioPlacesI18n.{lang}.v1.json"
        k_path = knowledge_dir / fname
        b_path = bundle_dir / fname
        if not k_path.exists():
            errors.append(f"Missing {k_path.relative_to(root)}")
            continue
        if not b_path.exists():
            errors.append(f"Missing {b_path.relative_to(root)}")
            continue
        k_bytes = k_path.read_bytes()
        b_bytes = b_path.read_bytes()
        if k_bytes != b_bytes:
            errors.append(f"Place sidecar drift between knowledge/ and Resources/I18n/: {fname}")
        doc = json.loads(k_bytes.decode("utf-8"))
        entries = doc.get("entries", {})
        if base_place_ids and set(entries.keys()) != base_place_ids:
            missing_ids = sorted(base_place_ids - set(entries.keys()))
            extra_ids = sorted(set(entries.keys()) - base_place_ids)
            errors.append(
                f"{fname}: entry key mismatch vs LioPlaces.v1.json "
                f"(entries={len(entries)}, base={len(base_place_ids)}, "
                f"missing={len(missing_ids)}, extra={len(extra_ids)})"
            )

    # 4. Every Swift file under ios/ with `case .korean` must also handle `.german`
    ios_dir = root / "ios"
    if ios_dir.exists():
        for swift_file in sorted(ios_dir.rglob("*.swift")):
            if "/.build/" in swift_file.as_posix():
                continue
            src = swift_file.read_text(encoding="utf-8")
            if re.search(r"case\b[^\n]*\.korean\b", src) and ".german" not in src:
                errors.append(f"Missing `.german` branch alongside `case .korean`: {swift_file.relative_to(root)}")

    # 5. Swept core Swift files must have zero binary `.text(en, zh)` regressions
    for rel in SWEPT_CORE_IOS_FILES:
        path = root / rel
        if not path.exists():
            errors.append(f"Swept core Swift file missing: {rel}")
            continue
        leaks = scan_binary_text_leaks(path.read_text(encoding="utf-8"))
        for line_no, snippet in leaks:
            errors.append(f"Binary .text(en, zh) regression in {rel}:{line_no}: {snippet}")

    # 5b. Directory-wide CJShell gate: every file in `ios/Modules/CJShell/Sources/CJShell/` outside
    # the frozen legacy M1-M4 dev probe allowlist must have zero binary `.text(en, zh)` calls.
    cjshell_dir = root / "ios/Modules/CJShell/Sources/CJShell"
    if not cjshell_dir.is_dir():
        errors.append("Missing ios/Modules/CJShell/Sources/CJShell directory")
    else:
        for swift_file in sorted(cjshell_dir.rglob("*.swift")):
            rel_in_cjshell = swift_file.relative_to(cjshell_dir).as_posix()
            if rel_in_cjshell in CJSHELL_LEGACY_FOUNDATION_ALLOWLIST:
                continue
            rel = swift_file.relative_to(root).as_posix()
            if rel in SWEPT_CORE_IOS_FILES:
                continue
            leaks = scan_binary_text_leaks(swift_file.read_text(encoding="utf-8"))
            for line_no, snippet in leaks:
                errors.append(f"Binary .text(en, zh) leak in CJShell {rel}:{line_no}: {snippet}")

    # 5c. Route Reel exporter must localize the Zero-PII badge (no hardcoded English `Text(verbatim: "Zero PII")`).
    reel_path = root / "ios/Modules/CJShell/Sources/CJLioUser/WalletKit/LioRouteReelExporter.swift"
    if reel_path.exists() and 'Text(verbatim: "Zero PII")' in reel_path.read_text(encoding="utf-8"):
        errors.append('LioRouteReelExporter.swift still contains hardcoded English `Text(verbatim: "Zero PII")`')

    # 6. Zero forbidden eSIM / VPN / GFW / Data routing region terms across all Commerce/*.swift
    commerce_dir = root / "ios/Modules/CJShell/Sources/CJLioUser/Commerce"
    if commerce_dir.exists():
        for path in sorted(commerce_dir.glob("*.swift")):
            rel = path.relative_to(root).as_posix()
            src = path.read_text(encoding="utf-8")
            # Exclude the forbiddenComplianceTerms constant array itself when scanning literals.
            filtered = re.sub(
                r"static\s+let\s+forbiddenComplianceTerms\s*:\s*\[String\]\s*=\s*\[[\s\S]*?\]",
                "",
                src,
            )
            for m in re.finditer(r'"((?:\\.|[^"\\\n])*)"', filtered):
                literal = m.group(1)
                hit = ESIM_FORBIDDEN_RE.search(literal)
                if hit:
                    line_no = filtered[: m.start()].count("\n") + 1
                    errors.append(f"Forbidden eSIM compliance phrase ({hit.group(0)!r}) in {rel}:{line_no}")

    return errors


def check_web(root: Path) -> list[str]:
    errors: list[str] = []

    seo_path = root / "web/src/data/seo.ts"
    if not seo_path.exists():
        errors.append("Missing web/src/data/seo.ts")
    else:
        seo = seo_path.read_text(encoding="utf-8")
        for loc in WEB_LOCALES_WITH_AR:
            if f"'{loc}'" not in seo and f'"{loc}"' not in seo and not re.search(rf"\b{loc}\s*:", seo):
                errors.append(f"web/src/data/seo.ts missing locale `{loc}` (must support 8 langs + ar)")

    for rel in (
        "web/src/pages/de/index.astro",
        "web/src/data/locales-de.ts",
        "web/src/data/guides-de.ts",
        "web/src/pages/ar/index.astro",
        "web/src/data/guides-ar.ts",
    ):
        if not (root / rel).exists():
            errors.append(f"Missing required web route/locale file: {rel}")

    i18n_js = root / "web/i18n.js"
    if not i18n_js.exists():
        errors.append("Missing web/i18n.js")
    else:
        src = i18n_js.read_text(encoding="utf-8")
        if not re.search(r'["\']?de["\']?\s*:\s*\{', src):
            errors.append("web/i18n.js missing German `de` translations")
        if not re.search(r'["\']?ar["\']?\s*:\s*\{', src):
            errors.append("web/i18n.js dropped Arabic `ar` translations")

    v4_i18n = root / "web/chat/v4_i18n.js"
    if not v4_i18n.exists():
        errors.append("Missing web/chat/v4_i18n.js")
    else:
        src = v4_i18n.read_text(encoding="utf-8")
        if "de:" not in src and '"de":' not in src:
            errors.append("web/chat/v4_i18n.js missing German (`de`) copy")
        if "блюд" not in src:
            errors.append("web/chat/v4_i18n.js missing Russian CLDR plural form `блюд`")

    api_chat = root / "web/api/chat.js"
    if not api_chat.exists():
        errors.append("Missing web/api/chat.js")
    else:
        src = api_chat.read_text(encoding="utf-8")
        if "'de'" not in src and '"de"' not in src:
            errors.append("web/api/chat.js missing German (`de`) locale acceptance")

    # Zero forbidden eSIM / VPN / GFW phrases across all web/src/data/guides-*.ts
    guides_dir = root / "web/src/data"
    if guides_dir.exists():
        for guide_file in sorted(guides_dir.glob("guides-*.ts")):
            rel = guide_file.relative_to(root).as_posix()
            src = guide_file.read_text(encoding="utf-8")
            for idx, line in enumerate(src.splitlines(), start=1):
                hit = ESIM_FORBIDDEN_RE.search(line)
                if hit:
                    errors.append(f"Forbidden eSIM/VPN compliance phrase ({hit.group(0)!r}) in {rel}:{idx}")

    return errors


def run_all_checks(root: Path = ROOT) -> list[str]:
    return check_backend(root) + check_ios(root) + check_web(root)


def main() -> int:
    errors = run_all_checks(ROOT)
    if errors:
        print(f"FAIL: 8-language parity gate found {len(errors)} issue(s):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(
        f"PASS: 8-language parity gate verified "
        f"(backend={len(REQUIRED_BACKEND_DE_MODULES)} modules + {len(SIDECAR_LANGS)} metro sidecars, "
        f"ios={len(IOS_LPROJ_DIRS)} .lproj + {len(SIDECAR_LANGS)} place sidecars + {len(SWEPT_CORE_IOS_FILES)} swept core files, "
        f"web=8 langs + ar)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
