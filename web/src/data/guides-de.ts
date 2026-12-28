import type { GuideEntry } from './guides-types';

export const GUIDES_DE: GuideEntry[] = [
  {
    slug: 'alipay-wechat-pay-china',
    category: 'money',
    categoryLabel: 'Bezahlen',
    seoTitle: 'Alipay & Weixin Pay in China für Ausländer (2026) — Go2China',
    seoDescription:
      'Geprüfter Leitfaden zum Verknüpfen von Visa, Mastercard, Amex oder JCB mit Weixin Pay und Alipay in Festlandchina, die offizielle 200-RMB-/3-%-Regel von Tenpay sowie Bargeld- und Steuererstattungstipps.',
    title: 'Alipay & Weixin Pay in China mit ausländischer Karte nutzen',
    summary:
      'Ausländische Bankkarte vor dem Flug verknüpfen, die geprüfte 200-RMB-Gebührenregel von Weixin Pay kennen, Bargeld als Reserve mitführen und ab 200 RMB Ausfuhrsteuer erstatten lassen.',
    verifiedAnswer:
      'Internationale Reisende können sich mit einer ausländischen oder chinesischen Handynummer bei WeChat (Weixin Pay), Alipay oder UnionPay registrieren und Karten mit Visa-, Mastercard-, UnionPay-, American-Express-, JCB-, Diners-Club- oder Discover-Logo hinterlegen. Laut geprüfter Tenpay-Regel entfällt bei Weixin Pay die Auslandsgebühr bei Einzelzahlungen bis 200 RMB; darüber fallen 3 % auf den Gesamtbetrag an. Für Alipay liegen in unserem Datensatz keine live geprüften Gebührenseiten vor — prüfe die Gebühr direkt im Alipay-Checkout.',
    appliesTo:
      'Kurzzeitbesucher aus dem Ausland (sowie Karteninhaber aus Hongkong, Macau und Taiwan) bei teilnehmenden Händlern in Festlandchina.',
    sources: [
      { label: 'China gov.cn: Leitfaden für ausländische Besucher (Zahlung & Banking)', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'China gov.cn: Zahlungsoptionen in Festlandchina', url: 'https://english.www.gov.cn/news/202404/11/content_WS6617c858c6d0868f4e8e5f4d.html' },
      { label: 'Tenpay: Gebührenregel für internationale Karten (Weixin Pay)', url: 'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html' },
      { label: 'Tenpay: Weixin Pay Nutzungsbedingungen (Anhang 2)', url: 'https://posts.tenpay.com/posts/cbddf0af6088c4080432b952163ea238.html' },
      { label: 'Staatliche Steuerverwaltung: Hinweise zur Ausfuhr-Steuererstattung', url: 'https://fgk.chinatax.gov.cn/zcfgk/c100012/c5240071/content.html' },
    ],
    sections: [
      {
        heading: 'Kann ich Visa, Mastercard oder andere Auslandskarten hinterlegen?',
        paragraphs: [
          'Ja. Installiere WeChat, Alipay oder UnionPay, registriere dich mit deiner ausländischen oder chinesischen Nummer und folge der Verifizierung deiner Bankkarte (Visa, Mastercard, UnionPay, Amex, JCB, Diners Club oder Discover).',
          'Die Verifizierung erfolgt über deine kartenausgebende Bank. Schlägt sie fehl, kontaktiere vor dem Abflug deine Bank oder den App-Support.',
        ],
        bullets: [
          'Laut Weixin-Pay-Anhang für ausländische Karten dient die verknüpfte Karte ausschließlich für Händlerzahlungen — keine privaten Geldtransfers oder Guthabenaufladungen.',
          'Führe zusätzlich eine physische Karte und etwas RMB-Bargeld als Reserve mit.',
        ],
      },
      {
        heading: 'Welche Gebühren und Limits sind offiziell belegt?',
        paragraphs: [
          'Wir trennen strikt zwischen geprüften Primärquellen und ungeprüften Blogangaben. In unserem geprüften Quellenbestand veröffentlicht derzeit nur Tenpay eine aktuelle Gebührenseite für Weixin Pay.',
        ],
        table: {
          caption: 'Geprüfte Zahlungsregeln & offene Punkte (geprüft am 2026-12-26)',
          headers: ['Punkt', 'Weixin Pay (Tenpay offiziell)', 'Alipay (Live-Regel)', 'Bankkarte & RMB-Bargeld'],
          rows: [
            ['Einzelzahlung ≤ 200 RMB', 'Keine App-Auslandsgebühr', 'Direkt im Alipay-Checkout prüfen', 'Keine App-Gebühr; Bank-FX prüfen'],
            ['Einzelzahlung > 200 RMB', '3 % auf den gesamten Rechnungsbetrag', 'Direkt im Alipay-Checkout prüfen', 'Abhängig von Händler & Bank'],
            ['Betragslimits', 'Nicht in Tenpay-Regel beziffert — in App & bei Bank prüfen', 'In Alipay-App & bei Bank prüfen', 'Limit deiner Bank / des Automaten'],
            ['Akzeptierte Marken', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Akzeptanzlogos vor Ort prüfen'],
          ],
        },
      },
      {
        heading: 'Bargeld in RMB & Steuererstattung bei Ausreise',
        paragraphs: [
          'Ausländische Währungen kannst du bei Bankfilialen, lizenzierten Wechselstuben und Wechselautomaten an Flughäfen tauschen oder per Geldautomat abheben.',
          'Besucher mit höchstens 183 zusammenhängenden Aufenthaltstagen können für unbenutzte Einkäufe in registrierten Tax-Refund-Geschäften ab 200 RMB Tagesumsatz eine Ausfuhr-Steuererstattung beantragen.',
        ],
      },
    ],
    relatedTool: {
      href: '/de/tools/alipay-wechat-fee-calculator',
      label: 'Kostenlosen Alipay- & Weixin-Pay-Gebührenrechner öffnen',
      desc: 'Berechne die geprüfte 200-RMB-/3-%-Regel von Tenpay samt Checkliste vor dem Abflug.',
    },
    faqs: [
      {
        q: 'Funktionieren Weixin Pay und Alipay ohne chinesisches Bankkonto?',
        a: 'Ja. Beide Apps akzeptieren ausländische Handynummern und internationale Bankkarten (Visa, Mastercard, UnionPay, Amex, JCB, Diners Club, Discover) für Händlerzahlungen.',
      },
      {
        q: 'Fallen die 3 % bei Weixin Pay auf den gesamten Betrag über 200 RMB an?',
        a: 'Ja, laut geprüfter Tenpay-Regel gelten die 3 % bei Beträgen über 200 RMB auf den gesamten Zahlungsbetrag. Prüfe stets die Gebührenanzeige vor der Bestätigung.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-visa-free-240-hour-transit',
    category: 'entry',
    categoryLabel: 'Einreise & Visum',
    seoTitle: 'China 240-Stunden-Transit & 30 Tage visafrei (2026) — Go2China',
    seoDescription:
      'Offizielle Übersicht zur 30-Tage-Visafreiheit (50 Länder) und zum 240-Stunden-Visafrei-Transit (57 Länder), Fristberechnung, Warnung vor kostenpflichtigen Fake-Einreisekarten und 12367-Hotline.',
    title: 'China visafrei (30 Tage) & 240-Stunden-Transit erklärt',
    summary:
      'Prüfe, ob dein Reisepass für 30 Tage visafreie Einreise (50 Länder) oder 240 Stunden Transit (57 Länder) berechtigt ist, wie die Frist zählt und wie du Fake-Websites für die Einreisekarte vermeidest.',
    verifiedAnswer:
      'Inhaber regulärer Reisepässe aus 50 Ländern — darunter Deutschland, Österreich und die Schweiz — können bis zu 30 Tage einseitig visafrei einreisen (49 Länder verlängert bis 31. Dezember 2028; Brunei ohne veröffentlichtes Enddatum). Reisende aus 57 Ländern qualifizieren sich für den 240-Stunden-Transit (10 Tage) über 65 Häfen/Flughäfen in 24 Provinzen mit bestätigtem Weiterflug in ein Drittland oder eine Drittregion. Direkte Hin- und Rückflüge gelten nicht als Transit. Für offizielle Rückfragen erreichst du die NIA-Hotline 12367 (rund um die Uhr).',
    appliesTo: 'Inhaber regulärer Reisepässe für Tourismus, Geschäftsreisen, Familienbesuche, Austausch oder Transit.',
    sources: [
      { label: 'MFA: Verlängerung der einseitigen Visafreiheit bis 31.12.2028', url: 'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html' },
      { label: 'NIA: Verlängerung für 49 Länder', url: 'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html' },
      { label: 'NIA: FAQ zur einseitigen Visafreiheit (50 Länder)', url: 'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html' },
      { label: 'NIA: 240-Stunden-Visafrei-Transit (57 Länder)', url: 'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html' },
      { label: 'Beijing FAO / NIA-Warnung vor Fake-Einreisekarten-Websites', url: 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html' },
    ],
    sections: [
      {
        heading: 'Unterschied zwischen 30 Tagen visafrei und 240-Stunden-Transit',
        paragraphs: [
          'Beide Regelungen haben eigene Länderlisten, Fristregeln und Bewegungszonen. Eine Kombination beider Zeiträume auf eigene Faust ist in den offiziellen Hinweisen nicht vorgesehen.',
        ],
        table: {
          caption: 'Offizieller Regelvergleich (geprüft am 2026-12-26)',
          headers: ['Regelung', 'Länder', 'Max. Aufenthalt', 'Fristbeginn', 'Gebietsgrenze', 'Weiterflugticket nötig?'],
          rows: [
            ['Einseitig visafrei (verlängert)', '49 (inkl. DE/AT/CH, UK & CA ab 17.02.2026)', '30 Tage pro Einreise', 'Tag nach Einreise', 'Keine in Mitteilung genannt', 'Nein'],
            ['Einseitig visafrei (Brunei)', '1 (Brunei; offen)', '30 Tage pro Einreise', 'Tag nach Einreise', 'Keine in Mitteilung genannt', 'Nein'],
            ['240-Stunden-Transit', '57 (inkl. USA, Singapur, Mexiko usw.)', '240 Stunden (10 Tage)', '00:00 Uhr am Folgetag', 'Ja — 24 Provinzen / 65 Übergänge', 'Ja — bestätigtes Ticket in Drittland/-region'],
          ],
        },
      },
      {
        heading: 'Einreisekarte kostenlos ausfüllen & Überziehung vermeiden',
        paragraphs: [
          'Die digitale Einreisekarte für Ausländer ist über die offizielle NIA-Seite, die 12367-App sowie offizielle WeChat-/Alipay-Miniprogramme komplett kostenlos — bezahle niemals Drittanbieter-Websites. Papierkarten und Terminals stehen an der Grenze weiter bereit.',
          'Wer länger bleiben muss, beantragt rechtzeitig vor Fristablauf eine Aufenthaltserlaubnis. Auskünfte zu Einreise und Aufenthalt erteilt die NIA-Hotline 12367 (24/7, Chinesisch/Englisch).',
        ],
      },
    ],
    relatedTool: {
      href: '/de/tools/visa-free-checker',
      label: 'Kostenlosen Visafrei- & 240h-Transit-Prüfer starten',
      desc: 'Wähle deinen Reisepass, deine Aufenthaltsdauer und Weiterreise für eine klare Zuordnung.',
    },
    faqs: [
      {
        q: 'Gilt die 30-Tage-Visafreiheit für deutsche, österreichische und Schweizer Pässe?',
        a: 'Ja, Deutschland, Österreich und die Schweiz gehören zu den 49 Ländern, deren 30-tägige einseitige Visafreiheit bis zum 31. Dezember 2028 verlängert wurde (Stand unserer Prüfung). Die endgültige Einreiseentscheidung trifft stets die Grenzbehörde.',
      },
      {
        q: 'Darf ich 30 Tage visafrei mit 240 Stunden Transit auf 40 Tage kombinieren?',
        a: 'Nein. Offizielle Mitteilungen sehen kein Aufaddieren beider Zeiträume vor. Beantrage für längere Aufenthalte vorab das passende Visum.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'book-china-attractions-foreign-passport',
    category: 'planning',
    categoryLabel: 'Tickets & Buchung',
    seoTitle: 'China-Sehenswürdigkeiten mit ausländischem Reisepass buchen (2026) — Go2China',
    seoDescription:
      'Geprüfte Buchungsfenster, Freigabezeiten (Pekinger Zeit) und Ruhetage für Verbotene Stadt, Nationalmuseum, Große Mauer, Terrakotta-Armee und Chengdu Panda Base.',
    title: 'Chinas Top-Sehenswürdigkeiten mit ausländischem Reisepass buchen',
    summary:
      'Genaue Vorbuchungsfristen, Freigabeuhrzeiten nach Pekinger Zeit, Montags-/Dienstagsschließungen und Passregeln für 15 geprüfte Museen und Wahrzeichen.',
    verifiedAnswer:
      'Für die meisten großen Museen und Welterbestätten ist eine personalisierte Vorabbuchung mit dem Original-Reisepass erforderlich. Der Palastmuseum-Vorverkauf (Verbotene Stadt) startet 7 Tage vorher um 20:00 Uhr Pekinger Zeit, das Chinesische Nationalmuseum 7 Tage vorher um 17:00 Uhr und das Chengdu Museum 14 Tage vorher um 19:00 Uhr. Achte auf Schließtage am Montag (bzw. Dienstag im Shanghai Museum Ost).',
    appliesTo: 'Internationale Besucher von Spitzenattraktionen in Peking, Xi’an, Chengdu und Shanghai.',
    sources: [
      { label: 'Palastmuseum (Verbotene Stadt) Offizieller Ticketverkauf', url: 'https://ticket.dpm.org.cn/' },
      { label: 'Chinesisches Nationalmuseum', url: 'https://www.chnmuseum.cn/' },
      { label: 'Mutianyu Große Mauer (offiziell)', url: 'https://www.mutianyugreatwall.com/' },
      { label: 'Terrakotta-Armee Museum Xi’an', url: 'https://www.bmy.com.cn/guide.html' },
      { label: 'Chengdu Research Base of Giant Panda Breeding', url: 'https://www.panda.org.cn/' },
      { label: 'Shanghai Museum (offiziell)', url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west' },
    ],
    sections: [
      {
        heading: 'Wann werden Tickets für Verbotene Stadt, Große Mauer & Co. freigeschaltet?',
        paragraphs: [
          'Alle Angaben stammen direkt aus dem geprüften Go2China-Regelwerk. Wo offizielle Stellen keine feste Uhrzeit veröffentlichen, kennzeichnen wir das transparent.',
        ],
        table: {
          caption: 'Wichtige geprüfte Ticketregeln (Pekinger Zeit CST, UTC+8)',
          headers: ['Sehenswürdigkeit', 'Stadt', 'Vorlauf', 'Freigabe', 'Ruhetag', 'Reisepass'],
          rows: [
            ['Palastmuseum (Verbotene Stadt)', 'Peking', '7 Tage vorher', '20:00', 'Montag (Feiertage offen)', 'Akzeptiert'],
            ['Chinesisches Nationalmuseum', 'Peking', '7 Tage vorher', '17:00', 'Montag (Feiertage offen)', 'Akzeptiert'],
            ['Tian’anmen-Platz', 'Peking', '7 Tage vorher', '12:00', 'Keiner genannt', 'Akzeptiert'],
            ['Mutianyu Große Mauer', 'Peking', '30 Tage vorher', 'Nicht veröffentlicht', 'Keiner genannt', 'Akzeptiert'],
            ['Terrakotta-Armee', 'Xi’an', 'Personalisiert nötig', 'Nicht veröffentlicht', 'Vor Ort prüfen', 'Akzeptiert'],
            ['Chengdu Panda Base', 'Chengdu', '14 Tage vorher', 'Nicht veröffentlicht', 'Teilweise Mo.*', 'Akzeptiert'],
            ['Chengdu Museum', 'Chengdu', '14 Tage vorher', '19:00', 'Montag (Feiertage offen)', 'Akzeptiert'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/de/tools/china-ticket-release-calculator',
      label: 'Ticket-Freigabezeit in deiner Zeitzone berechnen',
      desc: 'Umrechnung von Pekinger Zeit in deine Ortszeit samt kostenlosem .ics-Kalenderexport.',
    },
    faqs: [
      {
        q: 'Gibt es an der Verbotenen Stadt noch Tagestickets an der Kasse?',
        a: 'Nein. Das Palastmuseum verkauft keine Tagestickets vor Ort und autorisiert keine Drittanbieter. Buche 7 Tage vorher um 20:00 Uhr Pekinger Zeit auf ticket.dpm.org.cn.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-high-speed-train-12306',
    category: 'transport',
    categoryLabel: 'Bahn & Verkehr',
    seoTitle: 'China-Hochgeschwindigkeitszug: 12306-Buchung & Gepäck (2026) — Go2China',
    seoDescription:
      'Passverifizierung auf 12306 Englisch, Gepäckgrenzen (20 kg / 130 cm), Umbuchung und Grenzkontrolle am Bahnhof Hongkong West Kowloon.',
    title: 'Hochgeschwindigkeitszug & 12306-Guide für ausländische Reisende',
    summary:
      'Direkt mit dem Reisepass über 12306 Englisch buchen, die 20-kg-/130-cm-Gepäckgrenze beachten und die gemeinsame Grenzkontrolle in Hongkong West Kowloon verstehen.',
    verifiedAnswer:
      'Internationale Reisende können ihren Reisepass auf der offiziellen englischen 12306-Website oder -App verifizieren und Bahntickets direkt buchen. Nimm den Original-Reisepass mit und nutze am Bahnsteig bei Bedarf die manuelle Kontrollspur. Kostenloses Handgepäck: 20 kg pro Erwachsenem (10 kg Kinder) bei maximal 130 cm Gurtmaß (L+B+H) pro Gepäckstück.',
    appliesTo: 'Internationale Reisende in chinesischen Hochgeschwindigkeitszügen (EMU) und im Grenzverkehr nach Hongkong.',
    sources: [
      { label: 'China gov.cn: Passverifizierung & Bahntickets', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: '12306 Offizielle Gepäckregeln', url: 'https://kyfw.12306.cn/otn/gonggao/luggage.html' },
      { label: '12306 Hinweise für Züge nach Hongkong', url: 'https://kyfw.12306.cn/otn/gonggao/gsgxdp.html' },
      { label: 'China gov.cn: Grenzkontrolle West Kowloon', url: 'https://www.gov.cn/xinwen/2017-12/28/content_5251070.htm' },
    ],
    sections: [
      {
        heading: 'Gepäckgrenzen & Hongkong West Kowloon',
        paragraphs: [
          'Auf der Expressstrecke Guangzhou–Shenzhen–Hongkong erfolgen sowohl die chinesische als auch die Hongkonger Grenzkontrolle gebündelt im Bahnhof Hongkong West Kowloon.',
        ],
        table: {
          caption: 'Offizielle Gepäckgrenzen (geprüft am 2026-12-26)',
          headers: ['Zugart', 'Freigewicht (Erw. / Kind)', 'Max. Größe (L+B+H)', 'Hinweis'],
          rows: [
            ['Hochgeschwindigkeitszug (EMU)', '20 kg / 10 kg', '130 cm', 'Bahnhofshinweise zu verbotenen Gegenständen beachten'],
            ['Regulärer Reisezug', '20 kg / 10 kg', '160 cm', 'Standard-Bahngepäckregeln'],
            ['Grenzüberschreitend HK West Kowloon', '20 kg / 10 kg', '130 cm', 'Kein aufgegebenes Gepäck; 20 RMB/kg Übergewicht'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/de/tools/china-train-vs-flight',
      label: 'Hochgeschwindigkeitszug vs. Flug vergleichen',
      desc: 'Realistische Tür-zu-Tür-Reisezeiten für 15 wichtige Strecken in China.',
    },
    faqs: [
      {
        q: 'Muss ich in China ein Papierticket ausdrucken?',
        a: 'Nein. Dein Original-Reisepass dient als Ticket; falls das E-Gate ausländische Pässe nicht erkennt, gehe durch die besetzte Kontrollspur.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'didi-taxi-metro-china',
    category: 'transport',
    categoryLabel: 'Bahn & Verkehr',
    seoTitle: 'DiDi, Taxi & U-Bahn in China für Ausländer (2026) — Go2China',
    seoDescription:
      'DiDi mit ausländischer Nummer und Kreditkarte nutzen sowie geprüfte Unterschiede beim U-Bahn-Bezahlen in Peking, Shanghai, Chengdu, Chongqing und Shenzhen.',
    title: 'DiDi, Taxis und U-Bahn in China sicher nutzen',
    summary:
      'Nutze DiDi Greater China oder die Miniprogramme in Alipay/WeChat für Fahrten und beachte die stadtweisen Unterschiede beim U-Bahn-Zugang.',
    verifiedAnswer:
      'Internationale Reisende buchen Fahrten über Alipay (Transport → Taxi), WeChat (Me → Services → Mobility) oder die App Didi-Greater China mit ausländischer Nummer und Kreditkarte. Einzelfahrscheine für die U-Bahn gibt es landesweit an Automaten und Schaltern; das direkte Auflegen ausländischer Bankkarten am Drehkreuz unterscheidet sich jedoch je Stadt.',
    appliesTo: 'Ausländische Besucher im Stadtverkehr chinesischer Metropolen.',
    sources: [
      { label: 'China gov.cn: Fahrdienste & U-Bahn für Besucher', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Beijing gov: Ausländische Bankkarte am U-Bahn-Gate', url: 'https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202506/t20250616_4113709.html' },
      { label: 'Shanghai gov: U-Bahn-Servicecenter', url: 'https://www.shanghai.gov.cn/gwk/search/content/45e2177ec30648c696ad6f5b5b9739a1' },
    ],
    sections: [
      {
        heading: 'Stadtweise U-Bahn-Zahlungsregeln im Überblick',
        paragraphs: [
          'Kartenkauf am Serviceschalter ist nicht dasselbe wie direktes Tap-to-Ride am Drehkreuz. Prüfe die Regeln deiner Zielstadt:',
        ],
        table: {
          caption: 'Geprüfte U-Bahn-Regeln nach Stadt',
          headers: ['Stadt', 'Geprüfte Regel für ausländische Besucher', 'Geprüft'],
          rows: [
            ['Peking', 'Unterstützte Auslandskarten direkt am Gate auflegbar oder Ticket am Automaten', '2026-12-23'],
            ['Chengdu', 'Alipay mit verknüpfter Auslandskarte gilt in U-Bahn und Stadtbussen', '2026-12-26'],
            ['Shanghai', 'Servicecenter bieten Geldwechsel & Kartenkauf per POS (getrennt vom Gate-Tap)', '2026-12-23'],
            ['Chongqing', 'Ticketschalter akzeptieren Bargeld oder POS-Karte für Zeitkarten', '2026-12-23'],
            ['Shenzhen', 'Servicecenter akzeptieren Auslandskarten per POS für Tickets', '2026-12-23'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: 'Welche App ist für Taxis in China am einfachsten?',
        a: 'Alipay (Transport → Taxi) und die eigenständige App Didi-Greater China akzeptieren ausländische Handynummern und Kreditkarten.',
      },
    ],
  },
  {
    slug: 'china-esim-internet-guide',
    category: 'daily',
    categoryLabel: 'Mobilfunk & Essen',
    seoTitle: 'China SIM-Karte, eSIM & mobiles Internet für Touristen (2026) — Go2China',
    seoDescription:
      'Lokale SIM-Karte mit Reisepass bei China Telecom, China Mobile oder China Unicom, eSIM-Kompatibilität prüfen und Datenverbrauch im Blick behalten.',
    title: 'China SIM-Karte, eSIM & mobiles Daten-Guide für Reisende',
    summary:
      'So funktioniert die Passregistrierung für lokale SIM-Karten, worauf du bei Roaming und eSIM achten solltest und wie deine Karten offline griffbereit bleiben.',
    verifiedAnswer:
      'Ausländische Besucher können mit dem Original-Reisepass eine lokale chinesische SIM-Karte in offiziellen Filialen von China Telecom, China Mobile oder China Unicom beantragen. Prüfe Tarifvolumen, Laufzeit und Gerätekompatibilität direkt am Schalter. Vor dem Kauf einer Reise-eSIM solltest du sicherstellen, dass dein Smartphone entsperrt und eSIM-fähig ist.',
    appliesTo: 'Internationale Reisende bei der Planung von Mobilfunk und Daten in Festlandchina.',
    sources: [
      { label: 'China gov.cn: SIM-Karte mit Reisepass & mobile Datentipps', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
    ],
    sections: [
      {
        heading: 'Mobilfunk-Optionen ehrlich verglichen',
        paragraphs: [
          'Go2China nennt keine ungeprüften Drittanbieter-Preise und gibt keine Zusagen zum Zugriff auf bestimmte Dienste; prüfe stets die aktuellen Tarifbedingungen deines Anbieters und beachte örtliche Vorschriften.',
        ],
        table: {
          caption: 'Optionen für mobile Daten in China',
          headers: ['Option', 'Lokale +86-Nummer?', 'Filialbesuch mit Pass?', 'Wann sinnvoll'],
          rows: [
            ['Lokale SIM (Telecom / Mobile / Unicom)', 'Ja', 'Ja — Original-Reisepass nötig', 'Längere Reisen oder Bedarf an lokalen SMS/Anrufen'],
            ['Internationales Roaming des Heimatnetzes', 'Nein (Heimatnummer bleibt)', 'Nein', 'Kurztrips mit sofortigem Netz nach Landung'],
            ['Reise-eSIM (vorab auf entsperrtem Handy)', 'Meist reine Daten-eSIM', 'Nein (Anbieterbedingungen prüfen)', 'eSIM-fähige, freie Geräte mit schnellem Datenbedarf'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/de/tools/china-esim-compatibility-checker',
      label: 'Kostenlosen eSIM- & SIM-Lock-Prüfer öffnen',
      desc: 'Prüfe SIM-Lock, CH/A-Gerätebesonderheiten und lokale Alternativen in 10 Sekunden.',
    },
    faqs: [
      {
        q: 'Brauche ich eine +86-Nummer für WeChat oder Alipay?',
        a: 'Nein. Sowohl WeChat/Weixin Pay als auch Alipay lassen sich mit einer ausländischen Handynummer registrieren.',
      },
    ],
  },
  {
    slug: 'china-food-allergy-diet-cards',
    category: 'daily',
    categoryLabel: 'Mobilfunk & Essen',
    seoTitle: 'Chinesische Allergie- & Ernährungskarten (Kostenloses Tool, 2026) — Go2China',
    seoDescription:
      'Erstelle kostenlos eine chinesische Vollbild-Karte für Lebensmittelallergien, Nüsse, Schalentiere, Gluten, Halal oder vegetarische Kost — samt Hinweisen zu versteckten Zutaten und Notruf 120.',
    title: 'Allergie- & Ernährungskarten auf Chinesisch (kostenloser Generator)',
    summary:
      'Wähle deine Allergien oder Ernährungsregeln für eine klare chinesische Vollbild-Anzeige im Restaurant und erkenne versteckte Zutaten in Saucen und Brühen.',
    verifiedAnswer:
      'Nutze den integrierten Generator unten für klare chinesische Hinweise zu Erdnüssen, Nüssen, Schalentieren, Fisch, Gluten/Sojasauce, Milch, Eiern, Sesam, Schweinefleisch/Halal oder vegetarischer Kost. Wichtiger Sicherheitshinweis: Sprachkarten erleichtern die Verständigung, ersetzen aber KEINE medizinische Garantie — Kreuzkontamination in gemeinsamen Woks und Saucen ist häufig. Bei schweren allergischen Reaktionen in Festlandchina wähle sofort den Notruf 120.',
    appliesTo: 'Reisende mit Lebensmittelallergien, Unverträglichkeiten, Halal- oder vegetarischer Ernährung in Festlandchina.',
    sources: [
      { label: 'China gov.cn: Medizinischer Notruf 120', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Go2China Prüfmethodik', url: 'https://go2china.space/methodology' },
    ],
    embedAllergyWidget: true,
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Häufige versteckte Zutaten in chinesischen Küchen',
        paragraphs: [
          'Auch schlicht wirkende Gerichte enthalten oft Würzsaucen, tierische Fette oder gemeinsam genutztes Bratöl. Frage bei schweren Allergien immer direkt nach und verzichte im Zweifel auf das Gericht.',
        ],
        table: {
          caption: 'Typische versteckte Auslöser & chinesische Schlüsselbegriffe',
          headers: ['Einschränkung', 'Worauf achten', 'Chinesischer Begriff'],
          rows: [
            ['Erdnüsse / Nüsse', 'Speiseöl, Dips, kalte Nudeln, Kung-Pao-Gerichte', '花生 / 坚果 / 花生油'],
            ['Schalentiere & Fisch', 'Austernsauce, XO-Sauce, getrocknete Garnelen, Brühen', '虾 / 蟹 / 蚝油 / 鱼露'],
            ['Gluten / Zöliakie', 'Herkömmliche Sojasauce (Weizen), Nudeln, Teigtaschen', '麸质 / 小麦 / 普通酱油'],
            ['Kein Schwein / Halal', 'Schmalz beim Braten/Backen, Schweineknochenbrühe', '猪肉 / 猪油 / 清真'],
            ['Vegetarisch', 'Fleischbrühe an Gemüse, Austernsauce, Hackfleisch-Topping', '素食 / 不要肉汤 / 不要蚝油'],
            ['Sesam', 'Sesamöl zum Abschmecken, Fladenbrote, Hotpot-Dips', '芝麻 / 香油'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: 'Garantiert die chinesische Karte eine allergenfreie Zubereitung?',
        a: 'Nein. Sie hilft beim Kommunizieren, schließt aber gemeinsame Woks, Öle oder Würzsaucen nicht aus. Bei Unsicherheit wähle ein anderes Gericht. Im Notfall rufe 120.',
      },
    ],
  },
  {
    slug: 'china-emergency-numbers-embassies',
    category: 'safety',
    categoryLabel: 'Sicherheit & Hilfe',
    seoTitle: 'Notrufnummern in China, Hotline 12367 & Passverlust (2026) — Go2China',
    seoDescription:
      'Geprüfte Notrufnummern in Festlandchina (110 Polizei, 119 Feuerwehr, 120 Rettungsdienst), 24/7-Einreisehotline 12367 und Schritte bei verlorenem Reisepass.',
    title: 'Notrufnummern in China, Hotline 12367 & Hilfe bei Passverlust',
    summary:
      'Speichere die drei Notrufe (110, 119, 120), halte die Einreisehotline 12367 getrennt davon und wisse, was bei einem verlorenen Reisepass zuerst zu tun ist.',
    verifiedAnswer:
      'Wähle in Festlandchina im Notfall 110 für die Polizei, 119 für die Feuerwehr und 120 für den medizinischen Notdienst (Krankenwagen). Für Visa-, Aufenthalts- und Einreisefragen erreichst du die Hotline der National Immigration Administration unter 12367 (24/7 auf Chinesisch und Englisch in China) — sie ersetzt NICHT Polizei oder Krankenwagen. Bei Passverlust erstatte sofort Anzeige bei der nächsten Polizeiwache.',
    appliesTo: 'Alle internationalen Besucher in Festlandchina.',
    sources: [
      { label: 'China gov.cn: Notrufnummern & Passverlust', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'NIA: Mehrsprachige 24/7-Hotline 12367', url: 'https://www.nia.gov.cn/n1439376/c1439348/content.html' },
      { label: 'NIA: Übersicht zur Einreise-Hotline', url: 'https://www.nia.gov.cn/n794014/n794021/c1402193/content.html' },
    ],
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Wichtige Notruf- und Service-Nummern für Festlandchina',
        paragraphs: [
          'Speichere diese Nummern vor dem Abflug in deinen Kontakten. Wähle 12367 ausschließlich für Einreise- und Visafragen, niemals für medizinische Notfälle, Brände oder Straftaten.',
        ],
        table: {
          caption: 'Geprüfte offizielle Nummern (geprüft 2026-11-12 bis 2026-12-23)',
          headers: ['Nummer', 'Wofür', 'Wichtige Abgrenzung'],
          rows: [
            ['110', 'Polizei — Übergriff, Diebstahl, Verlustmeldung Reisepass', 'Polizeinotruf'],
            ['119', 'Feuerwehr & Rettung', 'Feuerwehrnotruf'],
            ['120', 'Krankenwagen / Medizinischer Notfall', 'Medizinischer Notruf'],
            ['12367', 'NIA-Hotline — Visum, Aufenthalt, Einreiseregeln', '24/7 (Chinesisch/Englisch in China); KEIN Polizei-/Rettungsnotruf'],
          ],
        },
      },
      {
        heading: 'Erste Schritte bei verlorenem Reisepass',
        paragraphs: [
          'Melde den Verlust sofort auf der nächsten Polizeiwache und lasse dir eine offizielle Verlustbescheinigung ausstellen. Kontaktiere anschließend die Botschaft oder das Konsulat deines Landes in China für ein Ersatzdokument.',
        ],
      },
    ],
    faqs: [
      {
        q: 'Gibt es bei der Hotline 12367 englischsprachige Hilfe?',
        a: 'Ja. Laut NIA ist die 12367 rund um die Uhr besetzt und bietet innerhalb Chinas Bedienung auf Chinesisch und Englisch.',
      },
    ],
  },
];
