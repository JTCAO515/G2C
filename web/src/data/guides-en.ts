import type { GuideEntry } from './guides-types';

export const GUIDES_EN: GuideEntry[] = [
  {
    slug: 'alipay-wechat-pay-china',
    category: 'money',
    categoryLabel: 'Payments',
    seoTitle: 'How to Use Alipay & Weixin Pay in China as a Foreigner (2026) — Go2China',
    seoDescription:
      'Verified guide to linking Visa, Mastercard, Amex or JCB to Weixin Pay and Alipay in mainland China, Weixin Pay’s official RMB 200 / 3% fee rule, cash backup and RMB 200 tax refunds.',
    title: 'How to use Alipay & Weixin Pay in China as a foreigner',
    summary:
      'Link an overseas bank card before you fly, know Weixin Pay’s verified RMB 200 fee rule, keep cash and a card as backup, and claim departure tax refunds from RMB 200.',
    verifiedAnswer:
      'International visitors can register on WeChat (Weixin Pay), Alipay or UnionPay using a foreign or Chinese phone number and link cards bearing Visa, Mastercard, UnionPay, American Express, JCB, Diners Club or Discover logos. For Weixin Pay, Tenpay’s verified rule waives the international card fee on single purchases of RMB 200 or less and charges 3% of the full amount above RMB 200. Official Alipay overseas-card fee and limit pages are not verified in our dataset, so confirm Alipay’s current fee directly at checkout before paying.',
    appliesTo: 'Short-term international visitors (and Hong Kong, Macao and Taiwan cardholders) paying participating merchants in mainland China.',
    sources: [
      { label: 'China gov.cn: Guide for foreign visitors (payment & banking)', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'China gov.cn: Payment options in mainland China', url: 'https://english.www.gov.cn/news/202404/11/content_WS6617c858c6d0868f4e8e5f4d.html' },
      { label: 'Tenpay: International card fee rule (Weixin Pay)', url: 'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html' },
      { label: 'Tenpay: Weixin Pay user service agreement (Appendix 2)', url: 'https://posts.tenpay.com/posts/cbddf0af6088c4080432b952163ea238.html' },
      { label: 'State Taxation Administration: Departure tax refund notices', url: 'https://fgk.chinatax.gov.cn/zcfgk/c100012/c5240071/content.html' },
    ],
    sections: [
      {
        heading: 'Can foreigners link Visa, Mastercard or other overseas cards to Weixin Pay and Alipay?',
        paragraphs: [
          'Yes. You can install WeChat, Alipay or UnionPay, register with either an overseas or mainland Chinese mobile number, and follow the in-app prompts to link a bank card showing Visa, Mastercard, UnionPay, American Express, JCB, Diners Club or Discover.',
          'Linking an overseas card requires verification by your issuing bank. If verification fails, contact the payment app’s customer support or your bank before flying so you are not stuck on arrival.',
        ],
        bullets: [
          'Under Weixin Pay’s international card appendix (unverified overseas card users), the linked card is for merchant payments only — you cannot transfer money peer-to-peer or top up a wallet balance.',
          'Payment apps are not the only option: keep a physical bank card and some RMB cash for venues displaying card-acceptance logos or small purchases.',
        ],
      },
      {
        heading: 'What are the verified fees and limits when paying with a foreign card?',
        paragraphs: [
          'We distinguish strictly between verified official rules and unverified third-party summaries. Only Tenpay’s Weixin Pay international card rule page states a current verified fee schedule in our source set.',
        ],
        table: {
          caption: 'Verified payment rules & honest coverage gaps (checked 2026-12-26)',
          headers: ['Item', 'Weixin Pay (Tenpay official)', 'Alipay (current live rule)', 'Bank cards & RMB cash'],
          rows: [
            ['Single purchase ≤ RMB 200', 'International card fee waived', 'Check Alipay app checkout page (not verified here)', 'No app surcharge; check bank FX fee'],
            ['Single purchase > RMB 200', '3% standard fee on the full purchase amount', 'Check Alipay app checkout page (not verified here)', 'Depends on merchant & issuer'],
            ['Numeric spending limits', 'Not published in Tenpay’s agreement — check app & issuer', 'Check Alipay app & issuer', 'Set by your issuing bank / ATM'],
            ['Card logos supported', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Check displayed acceptance logos'],
          ],
        },
        subsections: [
          {
            heading: 'Why does Go2China not quote an Alipay fee table?',
            paragraphs: [
              'Many travel blogs repeat RMB 200 / 3% figures for Alipay as well, but during our 2026-12-26 source review we did not locate an active, live Alipay rule page explicitly publishing overseas-card mainland consumer fees and limits. Always read the checkout fee line inside Alipay before confirming.',
            ],
          },
        ],
      },
      {
        heading: 'How can I get RMB cash or claim departure tax refunds?',
        paragraphs: [
          'You can exchange foreign currency for RMB cash at commercial bank branches (which also exchange small notes), licensed money changers, and self-service machines marked with an Exchange logo at airports, ports and city locations. International bank cards can also withdraw RMB at ATMs.',
          'Overseas visitors who have stayed in mainland China for no more than 183 consecutive days can claim a departure tax refund on unused goods bought at registered tax-refund shops.',
        ],
        table: {
          caption: 'Departure tax refund thresholds (checked 2026-12-08)',
          headers: ['Rule', 'Verified threshold or requirement'],
          rows: [
            ['Minimum daily spend (same shop)', 'RMB 200 (lowered from RMB 500 on 26 April 2025)'],
            ['Standard departure deadline', 'Within 90 days of purchase (unused, carried or accompanied baggage)'],
            ['Refund-on-the-spot deadline', 'Within 28 days, leaving via the agreed port (credit-card pre-auth required)'],
            ['Customs physical inspection', 'Since 1 July 2026: random under RMB 10,000; every claim RMB 10,000+ (do not check bags first)'],
            ['Payout format', 'RMB cash or bank transfer up to RMB 20,000; bank transfer only above RMB 20,000'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/tools/alipay-wechat-fee-calculator',
      label: 'Try the free Alipay & Weixin Pay Fee Calculator',
      desc: 'Calculate Tenpay’s verified RMB 200 / 3% rule, run an optional Alipay simulation and check off pre-trip setup steps.',
    },
    faqs: [
      {
        q: 'Can I use Weixin Pay or Alipay without a Chinese bank account?',
        a: 'Yes. Both apps allow registration with a foreign phone number and linking supported international cards (Visa, Mastercard, UnionPay, Amex, JCB, Diners Club or Discover) for merchant payments, subject to issuer verification.',
      },
      {
        q: 'Does Weixin Pay charge 3% on only the amount above RMB 200 or the whole bill?',
        a: 'According to Tenpay’s verified rule, above RMB 200 the standard fee is 3% of the full purchase amount — not only the excess above RMB 200. Always check the final fee shown at checkout.',
      },
      {
        q: 'Should I still carry RMB cash in China?',
        a: 'Yes, carrying a modest amount of RMB cash and a physical international card gives you a reliable backup if an app check fails or a merchant displays bank-card logos instead of mobile QR codes.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-visa-free-240-hour-transit',
    category: 'entry',
    categoryLabel: 'Entry & Visas',
    seoTitle: 'China 240-Hour Visa-Free Transit & 30-Day Visa-Free Guide (2026) — Go2China',
    seoDescription:
      'Official-source breakdown of China’s 50-country 30-day unilateral visa-free policy and 57-country 240-hour (10-day) transit rule, stay-clock math, arrival card warning and overstay penalties.',
    title: 'China visa-free & 240-hour transit rules explained',
    summary:
      'Check whether your passport qualifies for 30-day unilateral visa-free entry (50 countries) or 240-hour visa-free transit (57 countries), how stay days are counted, and how to avoid fake arrival-card sites.',
    verifiedAnswer:
      'Ordinary passport holders from 50 countries qualify for China’s 30-day unilateral visa-free entry (49 extended through 31 December 2028; Brunei has no published end date). Ordinary passport holders from 57 countries qualify for 240-hour (10-day) visa-free transit through 65 open ports in 24 provinces when holding a confirmed onward ticket to a third country or region. Round-trips back to your departure point do not qualify for transit, and work, study or journalism still require a visa.',
    appliesTo: 'Ordinary passport holders travelling to mainland China for tourism, business, family visits, exchanges or transit.',
    sources: [
      { label: 'MFA: Notice extending unilateral visa-free policy to 31 Dec 2028', url: 'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html' },
      { label: 'NIA: 49-country unilateral visa-free extension notice', url: 'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html' },
      { label: 'NIA: FAQs on unilateral visa-free policy (50 countries incl. Brunei)', url: 'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html' },
      { label: 'NIA: 240-hour visa-free transit policy (57 countries)', url: 'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html' },
      { label: 'Beijing FAO relaying NIA warning on fake arrival-card websites', url: 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html' },
    ],
    sections: [
      {
        heading: 'What is the difference between 30-day visa-free entry and 240-hour visa-free transit?',
        paragraphs: [
          'These are two separate policies with different country lists, clocks and movement rules. Official documents do not allow you to add the two stay lengths together yourself.',
        ],
        table: {
          caption: 'Official policy comparison (checked 2026-12-09)',
          headers: ['Policy', 'Countries', 'Max stay', 'Clock starts', 'Regional limit', 'Onward ticket required?'],
          rows: [
            ['Unilateral visa-free (extended)', '49 (incl. UK & Canada from 17 Feb 2026)', '30 days per entry', 'Day after entry', 'None stated in notice', 'No'],
            ['Unilateral visa-free (Brunei)', '1 (Brunei; no end date set)', '30 days per entry', 'Day after entry', 'None stated in notice', 'No'],
            ['240-hour visa-free transit', '57 (incl. US, Singapore, Mexico, etc.)', '240 hours (10 days)', '00:00 day after entry', 'Yes — 24 provinces / 65 open ports (city-only in 6 provinces)', 'Yes — confirmed ticket to third country or region'],
          ],
        },
      },
      {
        heading: 'What traps disqualify travellers from 240-hour visa-free transit?',
        paragraphs: [
          'Border inspection officers decide every entry under the law. Before relying on transit visa-free entry, check these four rules carefully:',
        ],
        bullets: [
          'No direct round-trips: flying back to the same country or region you departed from does not qualify as transit to a third country or region.',
          'City limits in 6 provinces: in Shanxi, Heilongjiang, Jiangxi, Guangxi, Sichuan and Yunnan, only the cities listed in NIA’s official table are permitted — travelling outside them violates the policy.',
          'Purpose restrictions: work, study, journalism and other activities needing prior approval still require an advance visa.',
          'Do not overstay: staying past a visa-free period without applying for a stay permit before expiry is illegal residence and may trigger warnings, fines, detention or repatriation.',
        ],
      },
      {
        heading: 'How do you submit China’s arrival card safely — and what if you need more days?',
        paragraphs: [
          'You can complete China’s foreigner arrival card online before flying for free via the official NIA web page, the NIA 12367 app, or official WeChat and Alipay mini-programs. Fake websites charge fees — never pay a third-party site to submit it. Kiosks and paper cards remain available at ports of entry.',
          'If you need to stay beyond your permitted window, apply before it expires: visa holders must apply at least 7 days before expiry; residence-permit holders at least 30 days before expiry; visa-free visitors must apply for a stay permit before the period ends. For live questions, call NIA hotline 12367 (24/7).',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/visa-free-checker',
      label: 'Try the free Visa-Free & 240h Transit Checker',
      desc: 'Select your passport, stay length and onward routing to see which official policy applies.',
    },
    faqs: [
      {
        q: 'Does China’s 30-day unilateral visa-free policy have a lifetime entry limit?',
        a: 'Per NIA’s verified notice, the unilateral policy can currently be used repeatedly with no published cap on entry count or cumulative days, provided every entry matches permitted purposes and passes border inspection.',
      },
      {
        q: 'Can I combine 30-day visa-free entry with 240-hour transit for 40 days?',
        a: 'No. Official documents do not say the two periods can be added together, so do not plan to stack them. Apply for the appropriate visa beforehand if you need more than 30 days.',
      },
      {
        q: 'Is it safe to use online services that charge to fill out China’s arrival card?',
        a: 'No. The NIA explicitly warns against fake fee-charging arrival-card sites. The official online form is completely free through NIA web, 12367 app, or official WeChat/Alipay mini-programs.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'book-china-attractions-foreign-passport',
    category: 'planning',
    categoryLabel: 'Tickets & Booking',
    seoTitle: 'How to Book China Attractions with a Foreign Passport (2026) — Go2China',
    seoDescription:
      'Verified passport booking rules, release windows, Beijing drop times and Monday/Tuesday closures for the Forbidden City, National Museum, Great Wall, Terracotta Warriors and Chengdu Panda Base.',
    title: 'How to book China’s top attractions with a foreign passport',
    summary:
      'Exact advance booking windows, Beijing-time drop hours, weekly closures and passport acceptance across 15 verified museums, walls and heritage sites.',
    verifiedAnswer:
      'Most flagship museums and heritage sites in China require real-name advance booking using the exact original passport you will carry at the gate. Release windows vary sharply — The Palace Museum (Forbidden City) opens 7 days ahead at 20:00 Beijing time, National Museum of China opens 7 days ahead at 17:00, and Chengdu Museum opens 14 days ahead at 19:00. Always check Monday closures before locking in flights or hotel nights.',
    appliesTo: 'International visitors booking major attractions in Beijing, Xi’an, Chengdu and Shanghai.',
    sources: [
      { label: 'The Palace Museum official ticketing', url: 'https://ticket.dpm.org.cn/' },
      { label: 'National Museum of China', url: 'https://www.chnmuseum.cn/' },
      { label: 'Mutianyu Great Wall official site', url: 'https://www.mutianyugreatwall.com/' },
      { label: 'Emperor Qinshihuang’s Mausoleum Site Museum (Terracotta Warriors)', url: 'https://www.bmy.com.cn/guide.html' },
      { label: 'Chengdu Research Base of Giant Panda Breeding', url: 'https://www.panda.org.cn/' },
      { label: 'Shanghai Museum official site', url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west' },
    ],
    sections: [
      {
        heading: 'When do tickets drop for the Forbidden City, Great Wall, Terracotta Warriors and Panda Base?',
        paragraphs: [
          'Every row below comes straight from Go2China’s verified attraction rulebook. Where an official site does not publish an exact release hour or explicitly mention passports, we say so plainly rather than guessing.',
        ],
        table: {
          caption: 'Key verified attraction booking rules (times in Beijing CST, UTC+8)',
          headers: ['Attraction', 'City', 'Window', 'Release hour', 'Closed weekday', 'Passport'],
          rows: [
            ['The Palace Museum (Forbidden City)', 'Beijing', '7 days ahead', '20:00', 'Monday (open public holidays)', 'Accepted'],
            ['National Museum of China', 'Beijing', '7 days ahead', '17:00', 'Monday (open public holidays)', 'Accepted'],
            ['Tian’anmen Square', 'Beijing', '7 days ahead', '12:00', 'None listed', 'Accepted'],
            ['Prince Gong’s Mansion', 'Beijing', '10 days ahead', '20:00', 'Monday (open public holidays)', 'Accepted'],
            ['Mutianyu Great Wall', 'Beijing', '30 days ahead', 'Not published', 'None listed', 'Accepted'],
            ['Badaling Great Wall', 'Beijing', 'Booking or on-site', 'Not published', 'Open daily', 'Accepted'],
            ['Terracotta Warriors', 'Xi’an', 'Real-name required', 'Not published', 'Check on-site', 'Accepted'],
            ['Shaanxi History Museum', 'Xi’an', '5 days ahead', '17:00', 'Monday (open public holidays)', 'Accepted'],
            ['Chengdu Panda Base', 'Chengdu', '14 days ahead', 'Not published', 'Partial Mon closures*', 'Accepted'],
            ['Chengdu Museum', 'Chengdu', '14 days ahead', '19:00', 'Monday (open public holidays)', 'Accepted'],
            ['Shanghai Museum (People’s Square)', 'Shanghai', 'Booking or on-site', '1st of month 12:00 (special)', 'Monday (open public holidays)', 'Not stated (Trip.com noted)'],
            ['Shanghai Museum East', 'Shanghai', 'Not required (general)', 'Not applicable', 'Tuesday (open public holidays)', 'Not stated'],
          ],
        },
        subsections: [
          {
            heading: 'What should you know about Monday closures and no-show penalties?',
            paragraphs: [
              'Most major Chinese museums close on Mondays (Shanghai Museum East and Shaanxi History Museum’s separate Qinhan Gallery close on Tuesdays), except on Chinese statutory public holidays. Confirm the venue’s holiday notice before assuming an exception applies.',
              'No-show penalties are enforced: The Palace Museum blocks booking for 60 days after 3 no-shows within 180 days; National Museum of China blocks for 30 days after 3 no-shows; Prince Gong’s Mansion blocks after 3 no-shows in 60 days.',
            ],
          },
        ],
      },
      {
        heading: 'Do you need WeChat or a third-party agent to book with a passport?',
        paragraphs: [
          'Not always — and for The Palace Museum, individual tickets are sold ONLY through the museum’s own channel, which authorizes no third-party agents. Chengdu Museum offers email booking in the English version of its system for visitors without WeChat, and Shanghai Museum notes that international visitors can book special-exhibition tickets via Trip.com.',
          'Always carry the exact physical passport used for the reservation. Some sites (such as Prince Gong’s Mansion and Chengdu Museum) ask passport holders to exchange the reservation for an entry pass at the service desk on arrival.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/china-ticket-release-calculator',
      label: 'Calculate exact ticket drops in your local timezone',
      desc: 'Live Beijing-to-local countdown, closure alerts and free .ics calendar export for all 15 verified venues.',
    },
    faqs: [
      {
        q: 'Can I buy Forbidden City same-day tickets at the gate?',
        a: 'No. The Palace Museum sells no same-day tickets and does not authorize third-party agents. Book 7 days ahead at 20:00 Beijing time on ticket.dpm.org.cn.',
      },
      {
        q: 'What is the daily visitor cap at Terracotta Warriors and Chengdu Panda Base?',
        a: 'Verified limits state 65,000 visitors per day at Emperor Qinshihuang’s Mausoleum Site Museum (Terracotta Warriors) and 85,000 visitors per day at Chengdu Panda Base.',
      },
      {
        q: 'Can visitors over 60 skip booking at Chengdu Panda Base or Chengdu Museum?',
        a: 'Official notices allow visitors aged 60+ to enter without booking using valid ID; at Chengdu Museum, foreign visitors without a Chinese ID card exchange at the enquiry counter.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-high-speed-train-12306',
    category: 'transport',
    categoryLabel: 'Trains & Transit',
    seoTitle: 'China High-Speed Train Guide: 12306 Passport Booking & Luggage (2026) — Go2China',
    seoDescription:
      'How foreigners verify a passport on 12306 English, carry-on luggage limits (20 kg / 130 cm), changes and refunds, Hong Kong West Kowloon co-location immigration and lost-passport rules.',
    title: 'China high-speed train & 12306 guide for foreign visitors',
    summary:
      'Book directly with your passport on 12306 English, pack within the 20 kg / 130 cm carry-on cap, and know how Hong Kong West Kowloon immigration works.',
    verifiedAnswer:
      'International visitors can verify their passport and book mainland high-speed rail tickets directly on the 12306 English website or app. Carry the original passport used to buy your ticket and use manual inspection lanes at gates if needed. Free carry-on allowance on mainland EMU and Hong Kong cross-border trains is 20 kg per adult (10 kg children, 35 kg diplomats) and 130 cm combined dimensions (L+W+H) per item.',
    appliesTo: 'International travellers riding mainland China high-speed (EMU) trains and Guangzhou–Shenzhen–Hong Kong cross-border rail.',
    sources: [
      { label: 'China gov.cn: Rail passport verification & ticketing', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: '12306 Official Luggage Rules', url: 'https://kyfw.12306.cn/otn/gonggao/luggage.html' },
      { label: '12306 Cross-Border Hong Kong Luggage Notice', url: 'https://kyfw.12306.cn/otn/gonggao/gsgxdp.html' },
      { label: 'China gov.cn: West Kowloon co-location immigration', url: 'https://www.gov.cn/xinwen/2017-12/28/content_5251070.htm' },
      { label: 'MTR High Speed Rail Luggage Guide', url: 'https://www.highspeed.mtr.com.hk/tc/guide/carriage-of-luggage.html' },
    ],
    sections: [
      {
        heading: 'How do foreigners book, change or refund tickets on 12306?',
        paragraphs: [
          'Use the official 12306 English website or app to complete real-name passport verification and book tickets directly. Changes and refunds can be processed on the 12306 English site, in the app, or at station ticket windows — service fees may apply depending on timing.',
          'Always carry the original passport you booked with. At station gates, manual verification lanes are staffed for foreign passports whenever automated scanners cannot read your document.',
        ],
      },
      {
        heading: 'What are the verified luggage weight and size limits on high-speed trains?',
        paragraphs: [
          'Luggage limits are strictly enforced at station security and boarding. Folding wheelchairs and folding baby strollers travel free and do not count toward your allowance.',
        ],
        table: {
          caption: 'Official China Railway luggage limits (checked 2026-12-07)',
          headers: ['Train type', 'Free weight (Adult / Child / Diplomat)', 'Max item size (L+W+H)', 'Checked baggage / overweight'],
          rows: [
            ['Mainland high-speed (EMU)', '20 kg / 10 kg / 35 kg', '130 cm (max 20 kg per item)', 'Follow station prohibited-items notice'],
            ['Conventional passenger train', '20 kg / 10 kg / 35 kg', '160 cm (rod items 200 cm)', 'Standard rail baggage rules'],
            ['Cross-border HK West Kowloon', '20 kg / 10 kg / 35 kg', '130 cm', 'No checked baggage; RMB 20/kg overweight'],
          ],
        },
      },
      {
        heading: 'Where do you clear immigration on the Hong Kong high-speed train?',
        paragraphs: [
          'On the Guangzhou–Shenzhen–Hong Kong Express Rail Link, BOTH mainland and Hong Kong immigration checks happen at Hong Kong West Kowloon Station — not at the mainland departure station. Inside West Kowloon Station, a Mainland Port Area handles mainland exit/entry and a Hong Kong Port Area handles Hong Kong checks. Running or stopped train carriages inside Hong Kong also count as the Mainland Port Area.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/china-train-vs-flight',
      label: 'Compare High-Speed Train vs Flight door-to-door',
      desc: 'See realistic total travel times across 15 major China corridors (including Guangzhou ↔ Hong Kong West Kowloon).',
    },
    faqs: [
      {
        q: 'Do I need to print a paper train ticket in mainland China?',
        a: 'No standard paper ticket is required for boarding — bring the original passport linked to your real-name booking and walk through the manual ticket-check lane if needed.',
      },
      {
        q: 'What if I lose my passport before a train trip?',
        a: 'Report the loss at a local police station first. At station ticket offices, agents or onboard, you may use a passport loss report certificate or a temporary travel document from your embassy/consulate with a valid visa or stay certificate.',
      },
      {
        q: 'Can I bring an oversized suitcase on the Hong Kong cross-border train?',
        a: 'Items must stay within 130 cm (L+W+H) and 20 kg per adult. Cross-border trains have no checked baggage service, and overweight luggage is charged RMB 20 per kg.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'didi-taxi-metro-china',
    category: 'transport',
    categoryLabel: 'Trains & Transit',
    seoTitle: 'DiDi, Taxis & Metro in China for Foreigners (City Rules, 2026) — Go2China',
    seoDescription:
      'How to book DiDi with a foreign number and international card, plus verified metro payment differences across Beijing, Shanghai, Chengdu, Chongqing and Shenzhen.',
    title: 'How to use DiDi, taxis and metro systems in China',
    summary:
      'Use DiDi Greater China or Alipay/WeChat mini-programs for ride-hailing, and check verified city-by-city metro payment differences before tapping your card.',
    verifiedAnswer:
      'International visitors can book ride-hailing through Alipay (Transport → Taxi), WeChat (Me → Services → Mobility), or the Didi-Greater China app using an overseas phone number and international credit card. For city metros, single-journey tickets remain available at counters and machines nationwide, while bank-card gate tapping differs by city — do not assume counter card POS equals tap-to-ride at gates.',
    appliesTo: 'Foreign visitors navigating urban rides and metro networks in major mainland China cities.',
    sources: [
      { label: 'China gov.cn: Ride-hailing & metro tickets for visitors', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Beijing gov: Overseas bank-card metro tap', url: 'https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202506/t20250616_4113709.html' },
      { label: 'Shanghai gov: Metro service centers', url: 'https://www.shanghai.gov.cn/gwk/search/content/45e2177ec30648c696ad6f5b5b9739a1' },
      { label: 'Sichuan gov: Chengdu Metro & bus mobile payment', url: 'https://www.sc.gov.cn/10462/c105710n/2025/1/14/f0abd0aee8264f0b803e710bcf753628.shtml' },
      { label: 'Chongqing gov: Rail Transit physical period passes', url: 'https://www.cq.gov.cn/ywdt/jrcq/202501/t20250103_14043418.html' },
      { label: 'Shenzhen gov: Metro POS ticket purchases', url: 'https://www.sz.gov.cn/en_szgov/news/infocus/SZCitywalk/NewsPolicies/Latestnews/content/post_11887532.html' },
    ],
    sections: [
      {
        heading: 'How can foreigners hail a DiDi ride without a Chinese phone number?',
        paragraphs: [
          'You have three official options: open DiDi inside Alipay (Transport → Taxi), open Mobility inside WeChat (Me → Services → Mobility), or download the standalone Didi-Greater China app, which accepts foreign mobile numbers and international credit cards at sign-up.',
          'For regular street taxis, always show the exact Chinese destination name and street address in large characters so there is zero confusion during noisy pickups.',
        ],
      },
      {
        heading: 'Can I tap a foreign credit card directly at Chinese metro gates?',
        paragraphs: [
          'Rules differ city by city. Buying a ticket with a foreign card at a counter is NOT the same as tapping your card directly at the turnstile.',
        ],
        table: {
          caption: 'Verified city metro rules (knowledge/visitor/entries/city-services.json)',
          headers: ['City', 'Verified foreign-visitor metro payment rule', 'Checked'],
          rows: [
            ['Beijing', 'Supported overseas bank cards can tap directly at rail gates or buy single-journey tickets at machines (check logos)', '2026-12-23'],
            ['Chengdu', 'Alipay linked to an overseas bank card pays rides across metro stations and city buses', '2026-12-26'],
            ['Shanghai', 'Metro service centers offer small-change exchange & domestic/overseas card ticket purchase (separate from gate tap)', '2026-12-23'],
            ['Chongqing', 'Ticket booths offer cash or accepted POS card payment for physical period passes (excludes Bitong Line)', '2026-12-23'],
            ['Shenzhen', 'Customer service centers accept supported overseas bank cards via POS for tickets (separate from gate tap)', '2026-12-23'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: 'Which app is easiest for tourists to book rides in China?',
        a: 'Alipay (Transport → Taxi) and the standalone Didi-Greater China app are both widely used by visitors because they accept overseas phone numbers and international cards.',
      },
      {
        q: 'Does Go2China charge extra or process DiDi payments?',
        a: 'No. Go2China prepares your Chinese driver address card and helps you decide when to ride vs take the metro; booking and payment happen directly inside DiDi.',
      },
      {
        q: 'What if my QR code or bank card fails at a metro turnstile?',
        a: 'Walk to the station customer service center or ticket booth — station staff handle gate issues and sell single-journey tickets directly.',
      },
    ],
  },
  {
    slug: 'china-esim-internet-guide',
    category: 'daily',
    categoryLabel: 'Connectivity & Food',
    seoTitle: 'China SIM Card, eSIM & Mobile Data Guide for Tourists (2026) — Go2China',
    seoDescription:
      'How to get a local Chinese SIM card with your passport at China Telecom, China Mobile or China Unicom, manage limited mobile data, and compare local SIMs vs home roaming.',
    title: 'China SIM card, eSIM & mobile data guide for tourists',
    summary:
      'Know how passport SIM registration works at mainland carrier offices, how to watch limited data caps, and what to check before relying on roaming or travel eSIMs.',
    verifiedAnswer:
      'Foreign visitors can apply for a mainland Chinese SIM card using their passport at official China Telecom, China Mobile or China Unicom service offices. Always confirm plan details, data allowance and device compatibility directly at the counter before buying. Because many tourist plans include limited data, switch mobile data off when idle or confirm a larger package with the operator.',
    appliesTo: 'International visitors planning mobile data and phone-number connectivity in mainland China.',
    sources: [
      { label: 'China gov.cn: Applying for a SIM with your passport & mobile data tips', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
    ],
    sections: [
      {
        heading: 'How do you buy a local SIM card in China with a foreign passport?',
        paragraphs: [
          'Visit a service office of one of China’s three major carriers — China Telecom, China Mobile or China Unicom — with your original passport. Confirm both the exact plan terms (validity, data cap, local voice/SMS) and whether your unlocked phone supports the carrier’s network bands before completing activation.',
          'Go2China does not publish unverified third-party eSIM pricing or guarantee access to specific blocked websites; always verify current terms and comply with local laws.',
        ],
        table: {
          caption: 'Connectivity options compared honestly (no unverified carrier prices)',
          headers: ['Option', 'Local +86 number?', 'Passport office visit?', 'Best fit'],
          rows: [
            ['Local carrier SIM (Telecom / Mobile / Unicom)', 'Yes', 'Yes — original passport required', 'Longer stays or needing local SMS/calls'],
            ['Home-carrier international roaming', 'No (keeps home number)', 'No', 'Short trips wanting instant service at landing'],
            ['Unlocked travel eSIM (bought pre-trip)', 'Usually data-only', 'No (verify provider terms)', 'eSIM-capable unlocked phones needing quick data'],
          ],
        },
      },
      {
        heading: 'How do I avoid running out of mobile data or losing access to street cards?',
        paragraphs: [
          'Check your plan’s data allowance before departing the airport. Many plans include limited data, so switching mobile data off when you are on hotel Wi-Fi or not actively navigating helps stretch a smaller package.',
          'Save your hotel’s Chinese name and address, flight confirmations, and key Go2China driver or allergy cards so they stay readable offline if signal drops underground or inside crowded markets.',
        ],
      },
    ],
    faqs: [
      {
        q: 'Which carriers sell SIM cards to tourists with a passport?',
        a: 'Per China’s official visitor guide, you can apply with your passport at China Telecom, China Mobile or China Unicom service offices. Confirm plan terms and device compatibility on-site.',
      },
      {
        q: 'Can Go2China confirm whether a specific third-party eSIM works on my phone?',
        a: 'Check your device’s carrier-lock and eSIM support directly with your handset maker and confirm coverage terms with the eSIM provider before flying.',
      },
      {
        q: 'Do I need a +86 Chinese phone number to use WeChat or Alipay?',
        a: 'No. Both WeChat/Weixin Pay and Alipay allow registration with an overseas phone number for linking supported international bank cards.',
      },
    ],
  },
  {
    slug: 'china-food-allergy-diet-cards',
    category: 'daily',
    categoryLabel: 'Connectivity & Food',
    seoTitle: 'Chinese Food Allergy & Diet Cards (Free Interactive Tool, 2026) — Go2China',
    seoDescription:
      'Build a free, full-screen Chinese food allergy, nut, shellfish, gluten, halal or vegetarian card to show restaurant staff in China — plus hidden ingredient warnings and emergency 120 info.',
    title: 'China food allergy & diet cards (free Chinese card builder)',
    summary:
      'Tick your allergies or dietary rules to display clear full-screen Chinese text to restaurant staff, and learn the most common hidden ingredients in Chinese sauces and broths.',
    verifiedAnswer:
      'Use the embedded card builder below to generate clear Chinese text covering peanuts, tree nuts, shellfish, fish, gluten/soy sauce, dairy, eggs, sesame, pork/lard (Halal) or vegetarian needs. Important safety limit: phrase cards assist communication but are NOT a medical guarantee — hidden sauces and shared woks mean cross-contamination is common. For severe reactions in mainland China, call 120 for emergency medical help.',
    appliesTo: 'Travellers with food allergies, intolerances, Halal or vegetarian requirements dining in mainland China.',
    sources: [
      { label: 'China gov.cn: Emergency medical number 120', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Go2China verification methodology', url: 'https://go2china.space/methodology' },
    ],
    embedAllergyWidget: true,
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Which hidden ingredients catch travellers off guard in Chinese restaurants?',
        paragraphs: [
          'Even dishes that look plain often rely on compound sauces, animal fats or shared cooking oil. Always ask staff directly before eating if you have a serious allergy.',
        ],
        table: {
          caption: 'Common hidden triggers & Chinese kitchen words',
          headers: ['Restriction', 'Watch out for', 'Key Chinese term'],
          rows: [
            ['Peanuts / tree nuts', 'Cooking oil, dipping sauces, cold noodles, kung pao dishes', '花生 / 坚果 / 花生油'],
            ['Shellfish & fish', 'Oyster sauce, XO sauce, dried shrimp, seafood stock', '虾 / 蟹 / 蚝油 / 鱼露'],
            ['Gluten / celiac', 'Regular soy sauce (wheat), noodles, dumplings, vinegar blends', '麸质 / 小麦 / 普通酱油'],
            ['Pork / Halal', 'Lard in stir-fries/pastries, pork bone broth in soup', '猪肉 / 猪油 / 清真'],
            ['Vegetarian', 'Meat stock in greens, oyster sauce, minced pork garnish', '素食 / 不要肉汤 / 不要蚝油'],
            ['Sesame', 'Sesame oil drizzled at plating, flatbreads, hotpot dips', '芝麻 / 香油'],
          ],
        },
      },
      {
        heading: 'What should you do if a restaurant cannot guarantee allergen safety?',
        paragraphs: [
          'If staff hesitate, smile nervously or say “maybe just a little,” do not rely on the dish. Choose a simpler venue, packaged food with a legible label, or a dish where you can verify every ingredient. Carry any prescribed medication (such as an epinephrine auto-injector) at all times, and dial 120 for emergency medical help in mainland China.',
        ],
      },
    ],
    faqs: [
      {
        q: 'Does showing a Chinese allergy card guarantee a kitchen is allergen-free?',
        a: 'No. A card helps overcome the language barrier, but kitchens often use shared woks, ladles, oils and compound sauces. If staff cannot confirm clearly, choose another dish or venue.',
      },
      {
        q: 'Does the embedded allergy card builder work offline?',
        a: 'Yes. Once this page is loaded in your browser, selecting items and opening full-screen Chinese text runs 100% locally with zero network requests.',
      },
      {
        q: 'What number do I call in China for a severe allergic reaction?',
        a: 'Call 120 for emergency medical help (ambulance) anywhere in mainland China, and show staff the full-screen severe-allergy message.',
      },
    ],
  },
  {
    slug: 'china-emergency-numbers-embassies',
    category: 'safety',
    categoryLabel: 'Safety & Help',
    seoTitle: 'China Emergency Numbers, 12367 Hotline & Lost Passport Steps (2026) — Go2China',
    seoDescription:
      'Verified emergency numbers in mainland China (110 police, 119 fire, 120 ambulance), 24/7 multilingual NIA hotline 12367, and step-by-step actions if you lose your passport.',
    title: 'China emergency numbers, 12367 hotline & lost passport guide',
    summary:
      'Save the three emergency lines (110, 119, 120), keep NIA’s 24/7 immigration hotline (12367) separate from police/ambulance, and know what to do first if your passport goes missing.',
    verifiedAnswer:
      'In mainland China, dial 110 for police (assault or property crime), 119 for fire, and 120 for emergency medical help. For visa, stay or entry questions, call the National Immigration Administration hotline 12367 (24/7 staffed service with Chinese and English inside China) — it is NOT a police or ambulance line. If you lose your passport, report it immediately to the nearest local police station.',
    appliesTo: 'All international visitors travelling in mainland China.',
    sources: [
      { label: 'China gov.cn: Emergency numbers & lost passport guidance', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'NIA: 12367 24/7 multilingual service hotline', url: 'https://www.nia.gov.cn/n1439376/c1439348/content.html' },
      { label: 'NIA: Exit and entry hotline overview', url: 'https://www.nia.gov.cn/n794014/n794021/c1402193/content.html' },
    ],
    highRiskPolicy: true,
    sections: [
      {
        heading: 'Which emergency numbers should you save before flying to China?',
        paragraphs: [
          'Save these numbers in your phone contacts and note that 12367 handles immigration questions only — never dial 12367 for medical emergencies, crime or fire.',
        ],
        table: {
          caption: 'Verified mainland China hotlines (checked 2026-11-12 to 2026-12-23)',
          headers: ['Number', 'When to call', 'Important distinction'],
          rows: [
            ['110', 'Police — assault, theft, property crime, missing passport help', 'Emergency police line'],
            ['119', 'Fire rescue', 'Emergency fire line'],
            ['120', 'Ambulance / emergency medical help', 'Emergency medical line'],
            ['12367', 'NIA hotline — visas, stays, residence permits, entry rules', '24/7 staffed (Chinese/English in China); NOT police or ambulance'],
          ],
        },
      },
      {
        heading: 'What should you do first if you lose your passport in China?',
        paragraphs: [
          'Report the loss to the local police station immediately and request a formal passport loss report certificate. Keep a digital copy of your passport photo page and entry stamp/visa in secure storage before departing so filing is faster.',
          'For domestic rail travel after losing a passport, station ticket offices, authorized agents or onboard staff accept a passport loss report certificate — or a temporary travel document issued by your embassy or consulate in China together with a valid visa or stay certificate.',
        ],
      },
      {
        heading: 'How should you keep your embassy or consulate contact details ready?',
        paragraphs: [
          'Go2China intentionally avoids listing hard-coded third-party embassy addresses and phone numbers that can move or change hours without notice. Before flying, bookmark your home country’s official embassy/consulate emergency duty line in Beijing and the nearest consular district (such as Shanghai, Guangzhou or Chengdu).',
        ],
      },
    ],
    faqs: [
      {
        q: 'Does NIA hotline 12367 work in English?',
        a: 'Yes. NIA’s official notice states 12367 offers staffed service 24 hours a day in multiple languages; from inside China you can choose Chinese or English.',
      },
      {
        q: 'Can I call 12367 instead of 110 if my passport is stolen?',
        a: 'No. Always report theft or a lost passport to the local police station (or dial 110 in an emergency) first, then contact your embassy/consulate and use 12367 only for exit/entry document questions.',
      },
      {
        q: 'Can I still board a high-speed train if my passport is lost?',
        a: 'Per China’s official guide, station ticket offices, agents or trains can use a passport loss report certificate, or an embassy/consulate temporary travel document with a valid visa or stay certificate.',
      },
    ],
  },
];
