import type { GuideEntry } from './guides-types';

export const GUIDES_FR: GuideEntry[] = [
  {
    slug: 'alipay-wechat-pay-china',
    category: 'money',
    categoryLabel: 'Paiements',
    seoTitle: 'Utiliser Alipay et Weixin Pay en Chine avec une carte étrangère (2026) — Go2China',
    seoDescription:
      'Guide officiel pour lier Visa, Mastercard, Amex ou JCB à Weixin Pay et Alipay en Chine : règle officielle Tenpay (200 RMB / 3 %), espèces de secours et détaxe dès 200 RMB.',
    title: 'Comment utiliser Alipay et Weixin Pay en Chine avec une carte étrangère',
    summary:
      'Liez votre carte bancaire avant le départ, connaissez la règle vérifiée de 200 RMB / 3 % de Weixin Pay, gardez un peu de liquide et demandez la détaxe dès 200 RMB.',
    verifiedAnswer:
      'Les visiteurs étrangers peuvent s’inscrire sur WeChat (Weixin Pay), Alipay ou UnionPay avec un numéro étranger ou chinois et lier une carte Visa, Mastercard, UnionPay, American Express, JCB, Diners Club ou Discover. Pour Weixin Pay, la règle Tenpay vérifiée exonère les frais de carte internationale jusqu’à 200 RMB par paiement et applique 3 % sur le montant total au-delà de 200 RMB. Les tarifs Alipay en direct n’étant pas vérifiés dans notre base, vérifiez toujours l’écran de paiement Alipay.',
    appliesTo: 'Visiteurs internationaux de court séjour (et cartes de Hong Kong, Macao et Taïwan) payant chez des commerçants participants en Chine continentale.',
    sources: [
      { label: 'China gov.cn : Guide des paiements pour les visiteurs étrangers', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'China gov.cn : Moyens de paiement en Chine continentale', url: 'https://english.www.gov.cn/news/202404/11/content_WS6617c858c6d0868f4e8e5f4d.html' },
      { label: 'Tenpay : Règle de frais carte internationale (Weixin Pay)', url: 'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html' },
      { label: 'Tenpay : Conditions de service (Annexe 2)', url: 'https://posts.tenpay.com/posts/cbddf0af6088c4080432b952163ea238.html' },
      { label: 'Administration fiscale (STA) : Détaxe au départ', url: 'https://fgk.chinatax.gov.cn/zcfgk/c100012/c5240071/content.html' },
    ],
    sections: [
      {
        heading: 'Peut-on lier Visa ou Mastercard à Weixin Pay et Alipay ?',
        paragraphs: [
          'Oui. Installez WeChat, Alipay ou UnionPay, inscrivez-vous avec votre numéro étranger ou un numéro chinois (+86), puis suivez les étapes pour ajouter une carte Visa, Mastercard, UnionPay, American Express, JCB, Diners Club ou Discover.',
          'La liaison nécessite une vérification par votre banque émettrice. En cas d’échec, contactez le support de l’application ou votre banque avant de partir.',
        ],
        bullets: [
          'Selon l’annexe internationale de Weixin Pay (comptes non vérifiés), la carte liée sert uniquement aux paiements marchands (pas de virement entre particuliers ni de recharge de solde).',
          'Gardez toujours une carte physique et un peu de liquide RMB en secours.',
        ],
      },
      {
        heading: 'Quels sont les frais et plafonds officiellement vérifiés ?',
        paragraphs: [
          'Seule la page officielle de Tenpay (Weixin Pay) est vérifiée dans notre base au 2026-12-26.',
        ],
        table: {
          caption: 'Règles de paiement vérifiées et limites connues (vérifié le 2026-12-26)',
          headers: ['Critère', 'Weixin Pay (Tenpay officiel)', 'Alipay (règle en direct)', 'Carte physique et espèces RMB'],
          rows: [
            ['Achat ≤ 200 RMB', 'Frais carte internationale offerts', 'Vérifier dans Alipay (non vérifié ici)', 'Sans frais d’app (voir frais bancaires FX)'],
            ['Achat > 200 RMB', '3 % sur le montant TOTAL', 'Vérifier dans Alipay (non vérifié ici)', 'Selon le commerçant et la banque'],
            ['Plafonds numériques', 'Non chiffrés dans l’accord — voir app/banque', 'Voir app Alipay et banque', 'Selon banque / distributeur ATM'],
            ['Réseaux acceptés', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Selon logos affichés'],
          ],
        },
      },
      {
        heading: 'Comment obtenir du cash RMB et demander la détaxe ?',
        paragraphs: [
          'Changez des devises aux banques commerciales (coupures petites incluses), aux bureaux de change agréés ou aux bornes marquées « Exchange » aux aéroports et ports. Les cartes internationales permettent aussi les retraits aux ATM.',
          'Les visiteurs séjournant moins de 183 jours consécutifs peuvent demander le remboursement de taxes sur les achats non utilisés dans les boutiques agréées.',
        ],
        table: {
          caption: 'Seuils de détaxe au départ (vérifié le 2026-12-26)',
          headers: ['Règle', 'Seuil vérifié'],
          rows: [
            ['Achat minimal (même jour, même boutique)', '200 RMB (abaissé de 500 RMB le 26 avril 2025)'],
            ['Délai de sortie standard', '90 jours maximum après achat'],
            ['Remboursement immédiat (pré-autorisation CB)', '28 jours maximum par le port convenu'],
            ['Contrôle douanier', 'Depuis le 1er juillet 2026 : aléatoire sous 10 000 RMB, systématique dès 10 000 RMB'],
            ['Mode de versement', 'RMB espèces ou virement ≤ 20 000 RMB ; virement seul > 20 000 RMB'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/tools/alipay-wechat-fee-calculator',
      label: 'Calculateur de frais Alipay / Weixin Pay',
      desc: 'Calculez la règle officielle Weixin Pay (200 RMB / 3 %) et préparez votre liste de contrôle.',
    },
    faqs: [
      {
        q: 'Faut-il un compte bancaire chinois pour payer avec Weixin Pay ou Alipay ?',
        a: 'Non. Les deux applications acceptent un numéro de téléphone étranger et les cartes internationales compatibles pour payer chez les commerçants.',
      },
      {
        q: 'Les 3 % de Weixin Pay s’appliquent-ils uniquement au-dessus de 200 RMB ?',
        a: 'Non. Au-delà de 200 RMB, la règle Tenpay applique 3 % sur le montant total de la transaction.',
      },
      {
        q: 'Dois-je encore emporter des espèces RMB ?',
        a: 'Oui, un peu de liquide RMB et une carte physique restent une bonne sécurité en cas de souci de réseau ou d’authentification.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-visa-free-240-hour-transit',
    category: 'entry',
    categoryLabel: 'Entrée & Visas',
    seoTitle: 'Transit sans visa 240h en Chine et exemption 30 jours (2026) — Go2China',
    seoDescription:
      'Analyse officielle des 50 pays exemptés 30 jours et des 57 pays éligibles au transit sans visa 240 heures (10 jours), calcul des délais et alerte sur les faux sites d’arrival card.',
    title: 'Exemption de visa 30 jours et transit sans visa 240 heures en Chine',
    summary:
      'Vérifiez si votre passeport relève de l’exemption unilatérale de 30 jours (50 pays) ou du transit 240h (57 pays), et évitez les faux sites payants.',
    verifiedAnswer:
      'Les passeports ordinaires de 50 pays bénéficient d’une entrée sans visa jusqu’à 30 jours (49 prolongés jusqu’au 31 décembre 2028 ; aucune date de fin publiée pour Brunei). De plus, 57 pays sont éligibles au transit sans visa de 240 heures (10 jours) via 65 ports ouverts dans 24 provinces avec un billet confirmé vers un pays ou territoire tiers. Un aller-retour simple ne fonctionne pas pour le transit.',
    appliesTo: 'Titulaires de passeports ordinaires voyageant en Chine continentale pour tourisme, affaires, famille, échanges ou transit.',
    sources: [
      { label: 'MFA : Prolongation de l’exemption unilatérale jusqu’au 31 déc. 2028', url: 'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html' },
      { label: 'NIA : Avis d’extension à 49 pays', url: 'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html' },
      { label: 'NIA : FAQ exemption unilatérale (50 pays avec Brunei)', url: 'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html' },
      { label: 'NIA : Politique de transit sans visa 240h (57 pays)', url: 'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html' },
      { label: 'Alerte NIA : faux sites de carte d’arrivée', url: 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html' },
    ],
    sections: [
      {
        heading: 'Quelle différence entre l’exemption 30 jours et le transit 240 heures ?',
        paragraphs: [
          'Il s’agit de deux régimes distincts : il est interdit de cumuler leurs durées soi-même.',
        ],
        table: {
          caption: 'Comparaison officielle (vérifié le 2026-12-26)',
          headers: ['Régime', 'Pays', 'Séjour max', 'Départ du décompte', 'Zone autorisée', 'Billet vers pays tiers ?'],
          rows: [
            ['Exemption unilatérale (prolongée)', '49 (RU et Canada dès 17 fév. 2026)', '30 jours / entrée', 'Lendemain de l’entrée', 'Aucune limite indiquée', 'Non'],
            ['Exemption unilatérale (Brunei)', '1 (sans date de fin publiée)', '30 jours / entrée', 'Lendemain de l’entrée', 'Aucune limite indiquée', 'Non'],
            ['Transit sans visa 240h', '57 (USA, Singapour, Mexique…)', '240 heures (10 jours)', '00h00 le lendemain', '24 provinces / 65 ports (6 provinces limitées aux villes listées)', 'Oui — billet confirmé'],
          ],
        },
      },
      {
        heading: 'Quelles erreurs disqualifient le transit 240 heures ?',
        paragraphs: ['La police aux frontières décide souverainement à chaque arrivée.'],
        bullets: [
          'Pas d’aller-retour direct vers le pays ou territoire de départ.',
          'Six provinces (Shanxi, Heilongjiang, Jiangxi, Guangxi, Sichuan, Yunnan) limitent le séjour aux villes figurant dans le tableau officiel de la NIA.',
          'Travail, études et journalisme nécessitent toujours un visa préalable.',
          'Tout dépassement sans permis de séjour constitue un séjour irrégulier (amendes, détention ou éloignement possibles).',
        ],
      },
      {
        heading: 'Comment remplir gratuitement la carte d’arrivée en ligne ?',
        paragraphs: [
          'Le service officiel est gratuit via le portail NIA, l’application NIA 12367 ou les mini-programmes officiels WeChat/Alipay. Ne payez jamais de faux site tiers. Des bornes et formulaires papier restent disponibles à l’arrivée.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/visa-free-checker',
      label: 'Testeur gratuit exemption 30j & transit 240h',
      desc: 'Sélectionnez votre passeport, la durée et l’itinéraire pour vérifier le régime applicable.',
    },
    faqs: [
      {
        q: 'Puis-je cumuler 30 jours sans visa et 240 heures de transit ?',
        a: 'Non. Les textes officiels ne permettent pas d’additionner ces deux régimes.',
      },
      {
        q: 'Hong Kong, Macao et Taïwan comptent-ils comme région tierce ?',
        a: 'Oui pour le transit depuis la Chine continentale, sous réserve d’un billet confirmé sous 240h et de ports éligibles.',
      },
      {
        q: 'La carte d’arrivée en ligne est-elle payante ?',
        a: 'Non. Elle est entièrement gratuite via les canaux officiels NIA / 12367.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'book-china-attractions-foreign-passport',
    category: 'planning',
    categoryLabel: 'Billets & Réservations',
    seoTitle: 'Réserver les monuments en Chine avec un passeport étranger (2026) — Go2China',
    seoDescription:
      'Fenêtres de mise en vente, horaires de Pékin (UTC+8) et fermetures hebdomadaires pour la Cité interdite, le Musée national, la Grande Muraille, l’Armée de terre cuite et les pandas de Chengdu.',
    title: 'Comment réserver les grands sites chinois avec un passeport étranger',
    summary:
      'Horaires exacts d’ouverture des ventes (heure de Pékin), fermetures du lundi/mardi et acceptation du passeport sur 15 sites vérifiés.',
    verifiedAnswer:
      'La plupart des musées majeurs exigent une réservation nominative à l’avance avec le passeport original présenté à l’entrée. La Cité interdite ouvre 7 jours avant à 20h00 (Pékin), le Musée national 7 jours avant à 17h00, et le Musée de Chengdu 14 jours avant à 19h00. Vérifiez les fermetures du lundi avant de réserver vols et hôtels.',
    appliesTo: 'Visiteurs internationaux réservant les sites phares de Pékin, Xi’an, Chengdu et Shanghai.',
    sources: [
      { label: 'Billetterie officielle du Palais impérial', url: 'https://ticket.dpm.org.cn/' },
      { label: 'Musée national de Chine', url: 'https://www.chnmuseum.cn/' },
      { label: 'Grande Muraille de Mutianyu', url: 'https://www.mutianyugreatwall.com/' },
      { label: 'Musée de l’Armée de terre cuite', url: 'https://www.bmy.com.cn/guide.html' },
      { label: 'Base des pandas géants de Chengdu', url: 'https://www.panda.org.cn/' },
      { label: 'Musée de Shanghai', url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west' },
    ],
    sections: [
      {
        heading: 'Quand ouvrent les billets des sites les plus demandés ?',
        paragraphs: [
          'Toutes les données proviennent directement de notre base vérifiée. Lorsqu’aucune heure officielle n’est publiée, nous l’indiquons clairement.',
        ],
        table: {
          caption: 'Règles de réservation vérifiées (heures de Pékin, UTC+8)',
          headers: ['Site', 'Ville', 'Délai', 'Heure d’ouverture', 'Fermeture', 'Passeport'],
          rows: [
            ['Cité interdite (Palace Museum)', 'Pékin', '7 jours avant', '20:00', 'Lundi (ouvert jours fériés)', 'Accepté'],
            ['Musée national de Chine', 'Pékin', '7 jours avant', '17:00', 'Lundi (ouvert jours fériés)', 'Accepté'],
            ['Place Tian’anmen', 'Pékin', '7 jours avant', '12:00', 'Non précisé', 'Accepté'],
            ['Manoir du prince Gong', 'Pékin', '10 jours avant', '20:00', 'Lundi (ouvert jours fériés)', 'Accepté'],
            ['Grande Muraille Mutianyu', 'Pékin', '30 jours avant', 'Non publiée', 'Non précisé', 'Accepté'],
            ['Armée de terre cuite', 'Xi’an', 'Nominatif requis', 'Non publiée', 'Vérifier sur place', 'Accepté'],
            ['Musée d’histoire du Shaanxi', 'Xi’an', '5 jours avant', '17:00', 'Lundi (ouvert jours fériés)', 'Accepté'],
            ['Base des pandas de Chengdu', 'Chengdu', '14 jours avant', 'Non publiée', 'Fermetures partielles lundi*', 'Accepté'],
            ['Musée de Chengdu', 'Chengdu', '14 jours avant', '19:00', 'Lundi (ouvert jours fériés)', 'Accepté'],
            ['Musée de Shanghai Est', 'Shanghai', 'Non requis (général)', 'Sans objet', 'Mardi (ouvert jours fériés)', 'Non précisé'],
          ],
        },
      },
      {
        heading: 'Faut-il obligatoirement WeChat ou un intermédiaire ?',
        paragraphs: [
          'Non : la Cité interdite vend ses billets individuels uniquement sur son canal officiel sans aucun agent tiers agréé. Le Musée de Chengdu propose une réservation par e-mail sur sa version anglaise, et le Musée de Shanghai cite Trip.com pour les expositions spéciales.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/china-ticket-release-calculator',
      label: 'Calculer l’heure d’ouverture dans votre fuseau horaire',
      desc: 'Compte à rebours Pékin → heure locale, alertes de fermeture et export .ics gratuit.',
    },
    faqs: [
      {
        q: 'Puis-je acheter un billet le jour même pour la Cité interdite ?',
        a: 'Non. Aucun billet jour même n’est vendu et aucun agent tiers n’est autorisé ; réservez 7 jours avant à 20h00 (Pékin) sur ticket.dpm.org.cn.',
      },
      {
        q: 'Quelle est la jauge quotidienne à Xi’an et Chengdu ?',
        a: '65 000 visiteurs par jour pour l’Armée de terre cuite et 80 000 par jour pour la Base des pandas de Chengdu.',
      },
      {
        q: 'Y a-t-il des pénalités en cas d’absence (no-show) ?',
        a: 'Oui : 3 absences sous 180 jours bloquent la Cité interdite pendant 60 jours ; 3 absences bloquent le Musée national pendant 30 jours.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-high-speed-train-12306',
    category: 'transport',
    categoryLabel: 'Trains & Transports',
    seoTitle: 'Train à grande vitesse en Chine et 12306 avec un passeport (2026) — Go2China',
    seoDescription:
      'Vérifier son passeport sur 12306 en anglais, franchise bagages (20 kg / 130 cm), modifications/remboursements et immigration à Hong Kong West Kowloon.',
    title: 'Guide du train à grande vitesse chinois et de 12306',
    summary:
      'Réservez directement sur 12306 en anglais avec votre passeport, respectez le plafond de 20 kg / 130 cm et comprenez le contrôle à West Kowloon.',
    verifiedAnswer:
      'Les étrangers peuvent vérifier leur passeport et réserver sur le site ou l’application 12306 en anglais. Emportez le passeport original utilisé pour l’achat et passez par les files manuelles en gare si besoin. La franchise bagage sur les trains EMU continentaux et vers Hong Kong est de 20 kg par adulte (10 kg enfant, 35 kg diplomate) et 130 cm (L+l+H).',
    appliesTo: 'Voyageurs internationaux empruntant les trains à grande vitesse continentaux et la liaison Guangzhou–Shenzhen–Hong Kong.',
    sources: [
      { label: 'China gov.cn : Réservation ferroviaire avec passeport', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: '12306 : Règles officielles bagages', url: 'https://kyfw.12306.cn/otn/gonggao/luggage.html' },
      { label: '12306 : Bagages transfrontaliers Hong Kong', url: 'https://kyfw.12306.cn/otn/gonggao/gsgxdp.html' },
      { label: 'China gov.cn : Co-localisation West Kowloon', url: 'https://www.gov.cn/xinwen/2017-12/28/content_5251070.htm' },
      { label: 'MTR High Speed Rail : Guide bagages', url: 'https://www.highspeed.mtr.com.hk/tc/guide/carriage-of-luggage.html' },
    ],
    sections: [
      {
        heading: 'Comment réserver, modifier ou annuler sur 12306 ?',
        paragraphs: [
          'Complétez la vérification nominative de votre passeport sur 12306 (version anglaise). Les modifications et remboursements se font en ligne ou au guichet, avec frais éventuels selon le délai.',
        ],
      },
      {
        heading: 'Quelles limites de poids et taille pour les bagages ?',
        paragraphs: ['Fauteuils roulants pliants et poussettes pliantes voyagent gratuitement hors franchise.'],
        table: {
          caption: 'Franchises bagages vérifiées (vérifié le 2026-12-26)',
          headers: ['Type de train', 'Poids (Adulte / Enfant / Diplomate)', 'Taille max (L+l+H)', 'Enregistrement / excédent'],
          rows: [
            ['Grande vitesse continental (EMU)', '20 kg / 10 kg / 35 kg', '130 cm (20 kg max/pièce)', 'Selon liste d’objets interdits'],
            ['Train classique', '20 kg / 10 kg / 35 kg', '160 cm (objets longs 200 cm)', 'Règles ferroviaires standard'],
            ['Transfrontalier HK West Kowloon', '20 kg / 10 kg / 35 kg', '130 cm', 'Pas d’enregistrement ; 20 RMB/kg excédent'],
          ],
        },
      },
      {
        heading: 'Où se passe l’immigration vers Hong Kong ?',
        paragraphs: [
          'Les contrôles continentaux et hongkongais ont tous deux lieu à la gare de Hong Kong West Kowloon (zone portuaire continentale et zone hongkongaise séparées). Les rames circulant ou stationnant à Hong Kong relèvent également de la zone continentale.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/china-train-vs-flight',
      label: 'Comparateur Train vs Avion porte-à-porte',
      desc: 'Comparez les temps réels porte-à-porte sur 15 liaisons majeures dont Canton ↔ Hong Kong West Kowloon.',
    },
    faqs: [
      {
        q: 'Faut-il imprimer un billet papier ?',
        a: 'Non : présentez le passeport original lié au billet (file manuelle si le lecteur automatique échoue).',
      },
      {
        q: 'Que faire si je perds mon passeport avant un train ?',
        a: 'Déclarez la perte au commissariat local puis utilisez le certificat de perte ou un titre temporaire d’ambassade avec visa/permis valide au guichet.',
      },
      {
        q: 'Peut-on enregistrer un gros bagage vers Hong Kong ?',
        a: 'Non. Il n’existe aucun service de bagages enregistrés vers West Kowloon ; au-delà de 20 kg le supplément est de 20 RMB/kg.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'didi-taxi-metro-china',
    category: 'transport',
    categoryLabel: 'Trains & Transports',
    seoTitle: 'DiDi, taxis et métro en Chine pour les étrangers (2026) — Go2China',
    seoDescription:
      'Commander DiDi avec un numéro étranger et une carte internationale, plus les différences vérifiées de paiement métro à Pékin, Shanghai, Chengdu, Chongqing et Shenzhen.',
    title: 'Comment utiliser DiDi, les taxis et le métro en Chine',
    summary:
      'Utilisez DiDi Greater China ou les mini-programmes Alipay/WeChat et vérifiez les règles métro propres à chaque ville.',
    verifiedAnswer:
      'Réservez des courses via Alipay (Transport → Taxi), WeChat (Me → Services → Mobility) ou l’application Didi-Greater China avec un numéro étranger et une carte internationale. Dans le métro, l’achat au guichet par carte ne signifie pas toujours un paiement sans contact direct aux portiques.',
    appliesTo: 'Visiteurs internationaux se déplaçant en ville en Chine continentale.',
    sources: [
      { label: 'China gov.cn : VTC et métro pour visiteurs', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Pékin gov : Paiement par carte étrangère au métro', url: 'https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202506/t20250616_4113709.html' },
      { label: 'Shanghai gov : Centres de service métro', url: 'https://www.shanghai.gov.cn/gwk/search/content/45e2177ec30648c696ad6f5b5b9739a1' },
      { label: 'Sichuan gov : Paiement mobile métro Chengdu', url: 'https://www.sc.gov.cn/10462/c105710n/2025/1/14/f0abd0aee8264f0b803e710bcf753628.shtml' },
      { label: 'Chongqing gov : Forfaits physiques métro', url: 'https://www.cq.gov.cn/ywdt/jrcq/202501/t20250103_14043418.html' },
      { label: 'Shenzhen gov : Achat billets POS métro', url: 'https://www.sz.gov.cn/en_szgov/news/infocus/SZCitywalk/NewsPolicies/Latestnews/content/post_11887532.html' },
    ],
    sections: [
      {
        heading: 'Comment commander un VTC DiDi sans numéro chinois ?',
        paragraphs: [
          'Trois voies officielles acceptent les numéros étrangers et cartes internationales : Alipay, WeChat ou l’app autonome Didi-Greater China. Pour les taxis de rue, montrez toujours le nom et l’adresse en grands caractères chinois.',
        ],
      },
      {
        heading: 'Peut-on passer une carte bancaire étrangère aux portiques du métro ?',
        paragraphs: ['Les règles varient selon les villes : ne confondez pas terminal POS au comptoir et tap direct aux portiques.'],
        table: {
          caption: 'Règles métro vérifiées par ville',
          headers: ['Ville', 'Règle vérifiée pour les cartes/visiteurs étrangers', 'Vérifié le'],
          rows: [
            ['Pékin', 'Cartes étrangères compatibles en sans contact aux portiques ou bornes', '2026-12-23'],
            ['Chengdu', 'Alipay lié à une carte étrangère accepté dans tout le métro et bus', '2026-12-26'],
            ['Shanghai', 'Comptoirs service : change petite monnaie et achat billet CB (distinct du portique)', '2026-12-23'],
            ['Chongqing', 'Guichets : espèces ou CB POS pour forfaits physiques (hors ligne Bitong)', '2026-12-23'],
            ['Shenzhen', 'Centres clients : CB étrangères acceptées en POS pour billets (distinct du portique)', '2026-12-23'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: 'Quelle application est la plus simple pour un VTC ?',
        a: 'Alipay (Transport → Taxi) et Didi-Greater China acceptent toutes deux numéros étrangers et cartes internationales.',
      },
      {
        q: 'Go2China encaisse-t-il les courses DiDi ?',
        a: 'Non : la réservation et le paiement se font directement dans DiDi.',
      },
      {
        q: 'Que faire si mon QR code ou ma carte échoue au portique ?',
        a: 'Adressez-vous au guichet / centre service de la station pour acheter un billet simple.',
      },
    ],
  },
  {
    slug: 'china-esim-internet-guide',
    category: 'daily',
    categoryLabel: 'Internet & Repas',
    seoTitle: 'Carte SIM, eSIM et données mobiles en Chine pour touristes (2026) — Go2China',
    seoDescription:
      'Obtenir une SIM chinoise avec son passeport chez China Telecom, China Mobile ou China Unicom, gérer les données limitées et comparer roaming et eSIM.',
    title: 'Guide carte SIM, eSIM et données mobiles en Chine',
    summary:
      'Découvrez l’inscription par passeport en boutique opérateur et comparez SIM locale, itinérance et eSIM sans prix inventés.',
    verifiedAnswer:
      'Vous pouvez demander une carte SIM locale avec votre passeport original dans une boutique China Telecom, China Mobile ou China Unicom. Confirmez toujours le forfait, le volume de données et la compatibilité de votre téléphone au comptoir avant d’acheter.',
    appliesTo: 'Visiteurs internationaux préparant leur connexion mobile en Chine continentale.',
    sources: [
      { label: 'China gov.cn : Obtenir une SIM avec passeport', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
    ],
    sections: [
      {
        heading: 'Comment obtenir une carte SIM locale avec un passeport ?',
        paragraphs: [
          'Rendez-vous en boutique officielle China Telecom, China Mobile ou China Unicom muni de votre passeport original. Go2China ne publie pas de tarifs eSIM tiers non vérifiés.',
        ],
        table: {
          caption: 'Options de connectivité comparées (sans tarifs non vérifiés)',
          headers: ['Option', 'Numéro +86 ?', 'Visite en boutique ?', 'Usage conseillé'],
          rows: [
            ['SIM locale (Telecom / Mobile / Unicom)', 'Oui', 'Oui (passeport original)', 'Séjours longs ou appels/SMS locaux'],
            ['Itinérance de votre opérateur', 'Non', 'Non', 'Courts séjours, actif dès l’atterrissage'],
            ['eSIM voyage (avant le départ)', 'Souvent data seule', 'Non (vérifier conditions)', 'Téléphones débloqués compatibles eSIM'],
          ],
        },
      },
      {
        heading: 'Comment économiser vos données et garder vos cartes accessibles ?',
        paragraphs: [
          'Coupez les données mobiles lorsque vous êtes sur le Wi-Fi de l’hôtel et gardez vos cartes chauffeur/allergies ainsi que l’adresse chinoise de l’hôtel disponibles hors ligne.',
        ],
      },
    ],
    faqs: [
      {
        q: 'Faut-il un numéro +86 pour Alipay ou WeChat ?',
        a: 'Non, les deux acceptent un numéro étranger pour lier une carte internationale.',
      },
      {
        q: 'Quels opérateurs vendent une SIM aux touristes ?',
        a: 'China Telecom, China Mobile et China Unicom dans leurs agences officielles sur présentation du passeport.',
      },
      {
        q: 'Go2China garantit-il le fonctionnement d’une eSIM précise ?',
        a: 'Vérifiez directement la compatibilité et les conditions auprès de votre fabricant et du fournisseur eSIM.',
      },
    ],
  },
  {
    slug: 'china-food-allergy-diet-cards',
    category: 'daily',
    categoryLabel: 'Internet & Repas',
    seoTitle: 'Cartes chinoises d’allergies alimentaires et régimes (2026) — Go2China',
    seoDescription:
      'Générez gratuitement une carte plein écran en chinois (arachides, fruits à coque, crustacés, gluten, halal, végétarien), plus alertes ingrédients cachés et numéro 120.',
    title: 'Cartes d’allergies alimentaires et régimes en chinois',
    summary:
      'Cochez vos allergies ou régimes pour afficher un texte chinois clair en plein écran au restaurant et repérer les ingrédients cachés.',
    verifiedAnswer:
      'Utilisez l’outil intégré ci-dessous pour générer une phrase chinoise claire (arachides, noix, crustacés, poisson, gluten/soja, lait, œufs, sésame, porc/saindoux Halal ou végétarien). Attention : c’est une aide linguistique, jamais une garantie médicale. En cas de réaction grave en Chine continentale, appelez le 120.',
    appliesTo: 'Voyageurs ayant des allergies alimentaires, intolérances, exigences Halal ou végétariennes en Chine continentale.',
    sources: [
      { label: 'China gov.cn : Urgences médicales 120', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Méthodologie de vérification Go2China', url: 'https://go2china.space/methodology' },
    ],
    embedAllergyWidget: true,
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Quels ingrédients cachés surprennent souvent dans la cuisine chinoise ?',
        paragraphs: ['Même des plats simples utilisent parfois des sauces composées ou du wok partagé.'],
        table: {
          caption: 'Allergènes fréquents et termes chinois utiles',
          headers: ['Restriction', 'Sources cachées courantes', 'Terme chinois'],
          rows: [
            ['Arachides / fruits à coque', 'Huile d’arachide, sauces froides, kung pao', '花生 / 坚果 / 花生油'],
            ['Crustacés & poisson', 'Sauce d’huître, sauce XO, bouillons', '虾 / 蟹 / 蚝油 / 鱼露'],
            ['Gluten / cœliaque', 'Sauce soja classique (blé), nouilles, raviolis', '麸质 / 小麦 / 普通酱油'],
            ['Porc / Halal', 'Saindoux dans les sautés/pâtisseries, bouillon de porc', '猪肉 / 猪油 / 清真'],
            ['Végétarien', 'Bouillon carné sur légumes, sauce d’huître', '素食 / 不要肉汤 / 不要蚝油'],
            ['Sésame', 'Huile de sésame ajoutée au dressage, pains, fondue', '芝麻 / 香油'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: 'Une carte allergie garantit-elle un plat sans allergène ?',
        a: 'Non. La contamination croisée est fréquente ; si le serveur hésite, choisissez un autre plat.',
      },
      {
        q: 'L’outil fonctionne-t-il hors ligne ?',
        a: 'Oui, une fois la page chargée, tout fonctionne localement dans le navigateur.',
      },
      {
        q: 'Quel numéro appeler en cas de réaction grave ?',
        a: 'Composez le 120 (ambulance) partout en Chine continentale.',
      },
    ],
  },
  {
    slug: 'china-emergency-numbers-embassies',
    category: 'safety',
    categoryLabel: 'Sécurité & Urgences',
    seoTitle: 'Numéros d’urgence en Chine, ligne 12367 et perte de passeport (2026) — Go2China',
    seoDescription:
      'Numéros vérifiés en Chine continentale (110 police, 119 pompiers, 120 ambulance), hotline NIA 12367 24h/24 et démarches en cas de perte de passeport.',
    title: 'Numéros d’urgence en Chine, ligne 12367 et passeport perdu',
    summary:
      'Mémorisez 110, 119 et 120, distinguez bien la ligne d’immigration 12367 et suivez les premières étapes si vous perdez votre passeport.',
    verifiedAnswer:
      'En Chine continentale, appelez le 110 (police), le 119 (pompiers) et le 120 (urgences médicales). Pour les questions de visa, séjour ou entrée, appelez la ligne 12367 de la NIA (24h/24, chinois et anglais en Chine) — ce n’est PAS un numéro de police ou d’ambulance. En cas de perte de passeport, signalez-la immédiatement au commissariat le plus proche.',
    appliesTo: 'Tous les visiteurs internationaux séjournant en Chine continentale.',
    sources: [
      { label: 'China gov.cn : Urgences et perte de passeport', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'NIA : Hotline multilingue 12367 24h/24', url: 'https://www.nia.gov.cn/n1439376/c1439348/content.html' },
      { label: 'NIA : Présentation de la hotline entrée/sortie', url: 'https://www.nia.gov.cn/n794014/n794021/c1402193/content.html' },
    ],
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Quels numéros enregistrer avant le départ ?',
        paragraphs: ['N’utilisez jamais le 12367 pour une urgence médicale, un vol ou un incendie.'],
        table: {
          caption: 'Numéros officiels vérifiés en Chine continentale',
          headers: ['Numéro', 'Quand appeler', 'Précision importante'],
          rows: [
            ['110', 'Police (agression, vol, aide passeport)', 'Urgence police'],
            ['119', 'Pompiers / incendie', 'Urgence incendie'],
            ['120', 'Ambulance / urgence médicale', 'Urgence médicale'],
            ['12367', 'NIA : visas, séjours, règles d’entrée', '24h/24 (chinois/anglais) ; PAS police ni ambulance'],
          ],
        },
      },
      {
        heading: 'Que faire immédiatement en cas de perte de passeport ?',
        paragraphs: [
          'Signalez la perte au commissariat local pour obtenir une attestation officielle de perte. Ce document (ou un titre de voyage temporaire de votre ambassade accompagné d’un visa/permis valide) permet de prendre le train au guichet.',
        ],
      },
    ],
    faqs: [
      {
        q: 'La hotline 12367 répond-elle en anglais ?',
        a: 'Oui, 24h/24 en chinois et en anglais depuis la Chine continentale.',
      },
      {
        q: 'Puis-je appeler le 12367 si on me vole mon passeport ?',
        a: 'Non : appelez d’abord le 110 ou rendez-vous au commissariat local.',
      },
      {
        q: 'Où trouver les numéros de mon ambassade ?',
        a: 'Go2China ne code pas en dur des adresses d’ambassades susceptibles de changer : enregistrez la ligne d’urgence officielle de votre consulat avant de partir.',
      },
    ],
  },
];
