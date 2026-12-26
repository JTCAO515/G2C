import type { GuideEntry } from './guides-types';

export const GUIDES_ES: GuideEntry[] = [
  {
    slug: 'alipay-wechat-pay-china',
    category: 'money',
    categoryLabel: 'Pagos',
    seoTitle: 'Usar Alipay y Weixin Pay en China con tarjeta extranjera (2026) — Go2China',
    seoDescription:
      'Guía verificada para vincular Visa, Mastercard, Amex o JCB en Weixin Pay y Alipay: regla oficial Tenpay (200 RMB / 3 %), efectivo de respaldo y devolución fiscal desde 200 RMB.',
    title: 'Cómo usar Alipay y Weixin Pay en China como turista extranjero',
    summary:
      'Vincula tu tarjeta antes de volar, conoce la regla oficial de 200 RMB / 3 % de Weixin Pay y guarda algo de efectivo RMB como respaldo.',
    verifiedAnswer:
      'Puedes registrarte en WeChat (Weixin Pay), Alipay o UnionPay con tu número extranjero o chino y vincular tarjetas Visa, Mastercard, UnionPay, American Express, JCB, Diners Club o Discover. En Weixin Pay, la regla verificada de Tenpay exime la comisión internacional hasta 200 RMB por compra y cobra el 3 % sobre el total cuando supera 200 RMB. Las tarifas en vivo de Alipay no están verificadas en nuestra base; revísalas en la pantalla de pago.',
    appliesTo: 'Visitantes internacionales de corta estancia (y tarjetas de Hong Kong, Macao y Taiwán) en comercios participantes de China continental.',
    sources: [
      { label: 'China gov.cn: Guía de pagos para visitantes extranjeros', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'China gov.cn: Opciones de pago en China continental', url: 'https://english.www.gov.cn/news/202404/11/content_WS6617c858c6d0868f4e8e5f4d.html' },
      { label: 'Tenpay: Regla de comisión de tarjeta internacional (Weixin Pay)', url: 'https://posts.tenpay.com/posts/9e70c66564910e6002958e997eabb18b.html' },
      { label: 'Tenpay: Acuerdo de usuario (Apéndice 2)', url: 'https://posts.tenpay.com/posts/cbddf0af6088c4080432b952163ea238.html' },
      { label: 'STA: Devolución de impuestos al salir', url: 'https://fgk.chinatax.gov.cn/zcfgk/c100012/c5240071/content.html' },
    ],
    sections: [
      {
        heading: '¿Puedo vincular Visa o Mastercard a Weixin Pay y Alipay?',
        paragraphs: [
          'Sí. Regístrate con tu número de teléfono extranjero o chino y sigue los pasos para añadir tarjetas Visa, Mastercard, UnionPay, American Express, JCB, Diners Club o Discover.',
          'La validación depende de tu banco emisor; conviene probarlo antes del viaje.',
        ],
      },
      {
        heading: '¿Cuáles son las comisiones verificadas y sus límites?',
        paragraphs: ['A fecha 2026-12-26 solo está verificada en esta base la regla oficial de Tenpay (Weixin Pay).'],
        table: {
          caption: 'Reglas de pago verificadas (2026-12-26)',
          headers: ['Concepto', 'Weixin Pay (Tenpay oficial)', 'Alipay (regla en vivo)', 'Tarjeta física y efectivo RMB'],
          rows: [
            ['Compra ≤ 200 RMB', 'Comisión internacional exenta', 'Revisar en Alipay (no verificado aquí)', 'Sin comisión de app (ver comisión FX bancaria)'],
            ['Compra > 200 RMB', '3 % sobre el importe TOTAL', 'Revisar en Alipay (no verificado aquí)', 'Depende de comercio y banco'],
            ['Límites numéricos', 'No publicados en el acuerdo — ver app/banco', 'Ver app Alipay y banco', 'Según tu banco / cajero ATM'],
            ['Marcas aceptadas', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Visa, Mastercard, UnionPay, Amex, JCB, Diners, Discover', 'Comprobar logos visibles'],
          ],
        },
      },
      {
        heading: '¿Cómo conseguir efectivo RMB y pedir la devolución de impuestos?',
        paragraphs: [
          'Puedes cambiar divisa en bancos comerciales, casas de cambio y máquinas «Exchange» en aeropuertos, o retirar RMB con tarjeta internacional en cajeros ATM.',
        ],
        table: {
          caption: 'Umbrales de tax refund al salir (verificado 2026-12-08)',
          headers: ['Regla', 'Requisito verificado'],
          rows: [
            ['Compra mínima (mismo día y tienda)', '200 RMB (bajó de 500 RMB el 26 abril 2025)'],
            ['Plazo estándar de salida', '90 días desde la compra'],
            ['Reembolso instantáneo (preautorización)', '28 días por el puerto acordado'],
            ['Inspección aduanera', 'Desde 1 julio 2026: aleatoria < 10 000 RMB; total ≥ 10 000 RMB'],
            ['Forma de cobro', 'Efectivo o transferencia ≤ 20 000 RMB; solo transferencia > 20 000 RMB'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/tools/alipay-wechat-fee-calculator',
      label: 'Calculadora de comisiones Alipay / Weixin Pay',
      desc: 'Calcula la regla Tenpay (200 RMB / 3 %) y revisa tu lista previa al viaje.',
    },
    faqs: [
      {
        q: '¿Necesito cuenta bancaria china?',
        a: 'No. Ambas apps permiten registrarse con número extranjero y vincular tarjetas internacionales para pagar en comercios.',
      },
      {
        q: '¿El 3 % de Weixin Pay es solo sobre lo que excede 200 RMB?',
        a: 'No. Si supera 200 RMB se cobra el 3 % sobre el importe total.',
      },
      {
        q: '¿Conviene llevar efectivo RMB?',
        a: 'Sí, una pequeña cantidad y una tarjeta física sirven como respaldo ante fallos de red o verificación.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-visa-free-240-hour-transit',
    category: 'entry',
    categoryLabel: 'Entrada y visados',
    seoTitle: 'Tránsito sin visado 240h en China y exención de 30 días (2026) — Go2China',
    seoDescription:
      'Explicación oficial de los 50 países con 30 días sin visado y 57 países con tránsito de 240 horas (10 días), cómputo de fechas y alerta contra webs falsas de arrival card.',
    title: 'Exención de visado 30 días y tránsito de 240 horas en China',
    summary:
      'Comprueba si tu pasaporte califica para 30 días sin visado (50 países) o tránsito 240h (57 países) y evita webs falsas de pago.',
    verifiedAnswer:
      '50 países cuentan con entrada sin visado de hasta 30 días con pasaporte ordinario (49 prorrogados hasta el 31 de diciembre de 2028; Brunéi sin fecha de cierre publicada). Además, 57 países pueden usar el tránsito sin visado de 240 horas (10 días) en 65 puertos abiertos de 24 provincias con billete confirmado hacia un tercer país o región.',
    appliesTo: 'Titulares de pasaportes ordinarios que viajen por turismo, negocios, familia, intercambios o tránsito.',
    sources: [
      { label: 'MFA: Prórroga hasta 31 dic 2028', url: 'https://www.mfa.gov.cn/wjbzwfwpt/kzx/tzgg/202612/t20261201_12070696.html' },
      { label: 'NIA: Aviso de 49 países', url: 'https://www.nia.gov.cn/n741440/n741577/c1829757/content.html' },
      { label: 'NIA: Preguntas frecuentes (50 países incl. Brunéi)', url: 'https://www.nia.gov.cn/n741440/n741577/c1829939/content.html' },
      { label: 'NIA: Tránsito sin visado 240h (57 países)', url: 'https://www.nia.gov.cn/n741440/n741577/c1731205/content.html' },
      { label: 'Aviso NIA: webs falsas de tarjeta de llegada', url: 'https://wb.beijing.gov.cn/en/express/202512/t20251231_4383257.html' },
    ],
    sections: [
      {
        heading: '¿Qué diferencia hay entre 30 días sin visado y tránsito 240 horas?',
        paragraphs: ['Son políticas separadas y no pueden sumarse entre sí por cuenta propia.'],
        table: {
          caption: 'Comparación oficial (2026-12-09)',
          headers: ['Política', 'Países', 'Máximo', 'Inicio del reloj', 'Límite de zona', '¿Billete a tercer país?'],
          rows: [
            ['Exención unilateral (prorrogada)', '49 (RU y Canadá desde 17 feb 2026)', '30 días / entrada', 'Día siguiente', 'No indicado en el aviso', 'No'],
            ['Exención unilateral (Brunéi)', '1 (sin fecha de fin)', '30 días / entrada', 'Día siguiente', 'No indicado en el aviso', 'No'],
            ['Tránsito sin visado 240h', '57 (EE. UU., Singapur, México…)', '240 horas (10 días)', '00:00 día siguiente', '24 provincias / 65 puertos (6 limitadas a ciudades)', 'Sí — confirmado'],
          ],
        },
      },
      {
        heading: '¿Qué errores impiden usar el tránsito de 240 horas?',
        paragraphs: ['La inspección fronteriza decide cada entrada.'],
        bullets: [
          'Los vuelos de ida y vuelta directos al mismo país no califican como tránsito.',
          'En Shanxi, Heilongjiang, Jiangxi, Guangxi, Sichuan y Yunnan solo valen las ciudades de la tabla oficial NIA.',
          'Trabajo, estudio y periodismo siguen requiriendo visado previo.',
          'La tarjeta de llegada oficial en línea es GRATUITA; evita webs de pago.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/visa-free-checker',
      label: 'Comprobador gratuito 30 días / tránsito 240h',
      desc: 'Elige tu pasaporte, días y ruta para consultar qué aviso oficial aplica.',
    },
    faqs: [
      {
        q: '¿Puedo juntar 30 días + 240 horas?',
        a: 'No. Los documentos oficiales no permiten sumar ambas estancias.',
      },
      {
        q: '¿Hong Kong, Macao y Taiwán cuentan como tercera región?',
        a: 'Sí para tránsito continental, con billete confirmado en 240h y puertos habilitados.',
      },
      {
        q: '¿Hay que pagar por la tarjeta de llegada online?',
        a: 'No, es gratuita a través de NIA, la app 12367 o miniprogramas oficiales de WeChat/Alipay.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'book-china-attractions-foreign-passport',
    category: 'planning',
    categoryLabel: 'Entradas y reservas',
    seoTitle: 'Reservar monumentos en China con pasaporte extranjero (2026) — Go2China',
    seoDescription:
      'Plazos de reserva, horas de Pekín y cierres semanales para la Ciudad Prohibida, Museo Nacional, Gran Muralla, Guerreros de Terracota y Base de Pandas.',
    title: 'Cómo reservar las principales atracciones de China con pasaporte',
    summary:
      'Ventanas exactas de salida en hora de Pekín (UTC+8), cierres de lunes/martes y reglas de pasaporte en 15 recintos verificados.',
    verifiedAnswer:
      'La mayoría de los grandes museos requieren reserva previa nominativa con el pasaporte original. La Ciudad Prohibida abre 7 días antes a las 20:00 (Pekín), el Museo Nacional 7 días antes a las 17:00 y el Museo de Chengdu 14 días antes a las 19:00.',
    appliesTo: 'Visitantes internacionales en Pekín, Xi’an, Chengdu y Shanghai.',
    sources: [
      { label: 'Ciudad Prohibida (venta oficial)', url: 'https://ticket.dpm.org.cn/' },
      { label: 'Museo Nacional de China', url: 'https://www.chnmuseum.cn/' },
      { label: 'Gran Muralla de Mutianyu', url: 'https://www.mutianyugreatwall.com/' },
      { label: 'Guerreros de Terracota', url: 'https://www.bmy.com.cn/guide.html' },
      { label: 'Base de Pandas de Chengdu', url: 'https://www.panda.org.cn/' },
      { label: 'Museo de Shanghai', url: 'https://www.shanghaimuseum.cn/mu/frontend/pg/service/visit-west' },
    ],
    sections: [
      {
        heading: '¿Cuándo salen a la venta las entradas?',
        paragraphs: ['Datos tomados directamente de nuestra base verificada.'],
        table: {
          caption: 'Reglas verificadas (hora de Pekín, UTC+8)',
          headers: ['Atracción', 'Ciudad', 'Antelación', 'Hora', 'Cierre', 'Pasaporte'],
          rows: [
            ['Ciudad Prohibida', 'Pekín', '7 días', '20:00', 'Lunes (abre festivos)', 'Aceptado'],
            ['Museo Nacional de China', 'Pekín', '7 días', '17:00', 'Lunes (abre festivos)', 'Aceptado'],
            ['Plaza de Tian’anmen', 'Pekín', '7 días', '12:00', 'No indicado', 'Aceptado'],
            ['Mansión del Príncipe Gong', 'Pekín', '10 días', '20:00', 'Lunes (abre festivos)', 'Aceptado'],
            ['Gran Muralla Mutianyu', 'Pekín', '30 días', 'No publicada', 'No indicado', 'Aceptado'],
            ['Guerreros de Terracota', 'Xi’an', 'Nominativa', 'No publicada', 'Confirmar allí', 'Aceptado'],
            ['Museo de Historia de Shaanxi', 'Xi’an', '5 días', '17:00', 'Lunes (abre festivos)', 'Aceptado'],
            ['Base de Pandas Chengdu', 'Chengdu', '14 días', 'No publicada', 'Cierres parciales lunes*', 'Aceptado'],
            ['Museo de Chengdu', 'Chengdu', '14 días', '19:00', 'Lunes (abre festivos)', 'Aceptado'],
            ['Museo de Shanghai Este', 'Shanghai', 'No requerida', 'No aplica', 'Martes (abre festivos)', 'No especificado'],
          ],
        },
      },
    ],
    relatedTool: {
      href: '/tools/china-ticket-release-calculator',
      label: 'Calcular salida de entradas en tu zona horaria',
      desc: 'Cuenta atrás Pekín → hora local, alertas de cierre y exportación .ics.',
    },
    faqs: [
      {
        q: '¿Hay entradas el mismo día para la Ciudad Prohibida?',
        a: 'No, y no autoriza agentes terceros. Reserva 7 días antes a las 20:00 (Pekín) en ticket.dpm.org.cn.',
      },
      {
        q: '¿Cuál es el aforo diario en Terracota y Pandas?',
        a: '65 000 visitantes/día en los Guerreros de Terracota y 85 000/día en la Base de Pandas de Chengdu.',
      },
      {
        q: '¿Puedo reservar el Museo de Chengdu sin WeChat?',
        a: 'Sí, la versión inglesa del sistema permite reservar por correo electrónico.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'china-high-speed-train-12306',
    category: 'transport',
    categoryLabel: 'Trenes y transporte',
    seoTitle: 'Tren de alta velocidad en China y 12306 con pasaporte (2026) — Go2China',
    seoDescription:
      'Cómo verificar tu pasaporte en 12306 inglés, límite de equipaje (20 kg / 130 cm), cambios y control migratorio en Hong Kong West Kowloon.',
    title: 'Guía del tren de alta velocidad chino y 12306',
    summary:
      'Reserva con tu pasaporte en 12306, respeta 20 kg / 130 cm de equipaje y conoce el cruce conjunto de West Kowloon.',
    verifiedAnswer:
      'Los extranjeros pueden verificar su pasaporte y comprar billetes en la web o app 12306 en inglés. Lleva el pasaporte original y usa el carril manual si hace falta. El equipaje gratuito en trenes EMU y hacia Hong Kong es de 20 kg adulto (10 kg niño, 35 kg diplomático) y 130 cm (L+A+H).',
    appliesTo: 'Viajeros internacionales en alta velocidad continental y el corredor Guangzhou–Shenzhen–Hong Kong.',
    sources: [
      { label: 'China gov.cn: Registro de pasaporte en 12306', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: '12306: Normas de equipaje', url: 'https://kyfw.12306.cn/otn/gonggao/luggage.html' },
      { label: '12306: Equipaje transfronterizo Hong Kong', url: 'https://kyfw.12306.cn/otn/gonggao/gsgxdp.html' },
      { label: 'China gov.cn: Co-localización West Kowloon', url: 'https://www.gov.cn/xinwen/2017-12/28/content_5251070.htm' },
      { label: 'MTR High Speed Rail: Equipaje', url: 'https://www.highspeed.mtr.com.hk/tc/guide/carriage-of-luggage.html' },
    ],
    sections: [
      {
        heading: '¿Cuáles son los límites verificados de equipaje?',
        paragraphs: ['Sillas de ruedas plegables y carritos plegables no cuentan contra la franquicia.'],
        table: {
          caption: 'Franquicias ferroviarias oficiales (2026-12-07)',
          headers: ['Tipo de tren', 'Peso gratuito (Adulto / Niño / Dipl.)', 'Tamaño máx. (L+A+H)', 'Facturación / exceso'],
          rows: [
            ['Alta velocidad continental (EMU)', '20 kg / 10 kg / 35 kg', '130 cm (máx. 20 kg/bulto)', 'Según lista de prohibidos'],
            ['Tren convencional', '20 kg / 10 kg / 35 kg', '160 cm (varas 200 cm)', 'Normativa ferroviaria estándar'],
            ['Transfronterizo HK West Kowloon', '20 kg / 10 kg / 35 kg', '130 cm', 'Sin facturación; 20 RMB/kg exceso'],
          ],
        },
      },
      {
        heading: '¿Dónde se pasa inmigración hacia Hong Kong?',
        paragraphs: [
          'Tanto el control de China continental como el de Hong Kong se completan en la estación Hong Kong West Kowloon. Los vagones circulando o detenidos en Hong Kong cuentan como zona continental.',
        ],
      },
    ],
    relatedTool: {
      href: '/tools/china-train-vs-flight',
      label: 'Comparador Tren vs Vuelo puerta a puerta',
      desc: 'Compara tiempos reales puerta a puerta en 15 corredores chinos (incl. Guangzhou ↔ Hong Kong).',
    },
    faqs: [
      {
        q: '¿Hay que imprimir el billete?',
        a: 'No, basta el pasaporte original vinculado a la reserva.',
      },
      {
        q: '¿Y si pierdo el pasaporte antes del tren?',
        a: 'Denúncialo en comisaría y presenta el certificado de pérdida o documento consular temporal con visado/permiso válido en taquilla.',
      },
      {
        q: '¿Puedo facturar maletas hacia Hong Kong?',
        a: 'No hay servicio de equipaje facturado hacia West Kowloon; el exceso se cobra a 20 RMB/kg.',
      },
    ],
    highRiskPolicy: true,
  },
  {
    slug: 'didi-taxi-metro-china',
    category: 'transport',
    categoryLabel: 'Trenes y transporte',
    seoTitle: 'DiDi, taxis y metro en China para extranjeros (2026) — Go2China',
    seoDescription:
      'Cómo pedir DiDi con número y tarjeta extranjera, más diferencias verificadas de pago en metro en Pekín, Shanghai, Chengdu, Chongqing y Shenzhen.',
    title: 'Cómo usar DiDi, taxis y el metro en China',
    summary:
      'Pide coche desde Alipay, WeChat o Didi-Greater China y revisa cómo paga cada ciudad en el metro.',
    verifiedAnswer:
      'Puedes pedir DiDi dentro de Alipay (Transport → Taxi), WeChat (Me → Services → Mobility) o la app Didi-Greater China con número extranjero y tarjeta internacional. En metro, pagar un billete en mostrador con tarjeta no siempre equivale a pasar la tarjeta directamente por el torno.',
    appliesTo: 'Visitantes internacionales moviéndose por ciudades de China continental.',
    sources: [
      { label: 'China gov.cn: VTC y billetes de metro', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Pekín gov: Tarjeta extranjera en torno', url: 'https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202506/t20250616_4113709.html' },
      { label: 'Shanghai gov: Centros de servicio', url: 'https://www.shanghai.gov.cn/gwk/search/content/45e2177ec30648c696ad6f5b5b9739a1' },
      { label: 'Sichuan gov: Pago móvil metro Chengdu', url: 'https://www.sc.gov.cn/10462/c105710n/2025/1/14/f0abd0aee8264f0b803e710bcf753628.shtml' },
      { label: 'Chongqing gov: Abonos físicos', url: 'https://www.cq.gov.cn/ywdt/jrcq/202501/t20250103_14043418.html' },
      { label: 'Shenzhen gov: Compra POS en metro', url: 'https://www.sz.gov.cn/en_szgov/news/infocus/SZCitywalk/NewsPolicies/Latestnews/content/post_11887532.html' },
    ],
    sections: [
      {
        heading: '¿Puedo pasar mi tarjeta extranjera directamente por el torno del metro?',
        paragraphs: ['Cada ciudad aplica su propia regla verificada.'],
        table: {
          caption: 'Reglas de metro verificadas por ciudad',
          headers: ['Ciudad', 'Regla verificada', 'Fecha'],
          rows: [
            ['Pekín', 'Tarjetas extranjeras compatibles pueden tocar directamente en tornos o máquinas', '2026-12-23'],
            ['Chengdu', 'Alipay con tarjeta extranjera sirve en todo el metro y autobuses', '2026-12-26'],
            ['Shanghai', 'Centros de servicio cambian moneda y venden billetes con tarjeta (distinto del torno)', '2026-12-23'],
            ['Chongqing', 'Taquillas venden abonos físicos con efectivo o POS (excluye línea Bitong)', '2026-12-23'],
            ['Shenzhen', 'Atención al cliente acepta tarjetas extranjeras vía POS (distinto del torno)', '2026-12-23'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: '¿Qué app es más práctica para pedir taxi?',
        a: 'Alipay y Didi-Greater China aceptan números y tarjetas extranjeras.',
      },
      {
        q: '¿Go2China cobra los viajes de DiDi?',
        a: 'No; reserva y pago ocurren directamente en DiDi.',
      },
      {
        q: '¿Qué hago si falla mi QR o tarjeta en el metro?',
        a: 'Acude al centro de atención al cliente para comprar billete sencillo.',
      },
    ],
  },
  {
    slug: 'china-esim-internet-guide',
    category: 'daily',
    categoryLabel: 'Internet y comida',
    seoTitle: 'Tarjeta SIM, eSIM y datos móviles en China (2026) — Go2China',
    seoDescription:
      'Cómo sacar una SIM china con pasaporte en China Telecom, China Mobile o China Unicom y comparar roaming frente a eSIM.',
    title: 'Guía de tarjeta SIM, eSIM y datos móviles en China',
    summary:
      'Requisitos de pasaporte en operadoras locales y consejos para ahorrar datos sin inventar tarifas de terceros.',
    verifiedAnswer:
      'Puedes pedir una SIM local con tu pasaporte original en oficinas oficiales de China Telecom, China Mobile o China Unicom. Confirma siempre la tarifa, datos incluidos y compatibilidad del teléfono en mostrador.',
    appliesTo: 'Visitantes internacionales planificando conectividad móvil en China continental.',
    sources: [
      { label: 'China gov.cn: SIM con pasaporte y uso de datos', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
    ],
    sections: [
      {
        heading: '¿Cómo comparar SIM local, roaming y eSIM?',
        paragraphs: ['Go2China no inventa tarifas ni promete acceso garantizado a servicios externos concretos.'],
        table: {
          caption: 'Comparativa honesta de conectividad',
          headers: ['Opción', '¿Número +86?', '¿Oficina con pasaporte?', 'Ideal para'],
          rows: [
            ['SIM local (Telecom / Mobile / Unicom)', 'Sí', 'Sí (pasaporte original)', 'Estancias largas o llamadas/SMS locales'],
            ['Roaming de tu operadora', 'No', 'No', 'Viajes cortos con conexión al aterrizar'],
            ['eSIM de viaje', 'Suele ser solo datos', 'No (ver condiciones)', 'Móviles desbloqueados con eSIM'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: '¿Necesito número +86 para Alipay o WeChat?',
        a: 'No, ambas apps aceptan número extranjero para vincular tarjetas internacionales.',
      },
      {
        q: '¿Qué operadoras venden SIM con pasaporte?',
        a: 'China Telecom, China Mobile y China Unicom en oficinas oficiales.',
      },
      {
        q: '¿Cómo evito quedarme sin datos?',
        a: 'Desactiva los datos móviles cuando no los necesites y guarda tarjetas/direcciones en modo sin conexión.',
      },
    ],
  },
  {
    slug: 'china-food-allergy-diet-cards',
    category: 'daily',
    categoryLabel: 'Internet y comida',
    seoTitle: 'Tarjetas de alergias y dieta en chino (2026) — Go2China',
    seoDescription:
      'Crea gratis una tarjeta en chino a pantalla completa para alergias (cacahuete, marisco, gluten, halal, vegetariano), salsas ocultas y teléfono 120.',
    title: 'Tarjetas de alergias alimentarias y dieta en chino',
    summary:
      'Marca tus restricciones para mostrar texto grande en chino al restaurante y conocer ingredientes ocultos habituales.',
    verifiedAnswer:
      'Usa el generador integrado para mostrar en pantalla completa alergias o dietas en chino. Aviso clave: no es garantía médica; la contaminación cruzada es común. Para reacciones graves en China continental llama al 120.',
    appliesTo: 'Viajeros con alergias, intolerancias, dieta Halal o vegetariana en China continental.',
    sources: [
      { label: 'China gov.cn: Número de emergencias médicas 120', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'Metodología Go2China', url: 'https://go2china.space/methodology' },
    ],
    embedAllergyWidget: true,
    highRiskPolicy: true,
    sections: [
      {
        heading: '¿Qué ingredientes ocultos suelen pasar desapercibidos?',
        paragraphs: ['Incluso platos sencillos pueden llevar caldos animales o salsas con trigo/marisco.'],
        table: {
          caption: 'Alérgenos frecuentes y términos chinos',
          headers: ['Restricción', 'Dónde se esconde', 'Término en chino'],
          rows: [
            ['Cacahuete / frutos secos', 'Aceite de cacahuete, salsas frías, kung pao', '花生 / 坚果 / 花生油'],
            ['Marisco y pescado', 'Salsa de ostras, salsa XO, caldos', '虾 / 蟹 / 蚝油 / 鱼露'],
            ['Gluten / celíaco', 'Salsa de soja común (trigo), fideos, dumplings', '麸质 / 小麦 / 普通酱油'],
            ['Cerdo / Halal', 'Manteca de cerdo, caldo de hueso de cerdo', '猪肉 / 猪油 / 清真'],
            ['Vegetariano', 'Caldo de carne en verduras, salsa de ostras', '素食 / 不要肉汤 / 不要蚝油'],
            ['Sésamo', 'Aceite de sésamo al servir, panes planos', '芝麻 / 香油'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: '¿Mostrar la tarjeta garantiza comida sin alérgenos?',
        a: 'No. Si el personal duda, elige otro plato o restaurante.',
      },
      {
        q: '¿Funciona sin internet?',
        a: 'Sí, una vez cargada la página funciona 100 % en local.',
      },
      {
        q: '¿A qué número llamo por una reacción grave?',
        a: 'Al 120 (ambulancia) en toda China continental.',
      },
    ],
  },
  {
    slug: 'china-emergency-numbers-embassies',
    category: 'safety',
    categoryLabel: 'Seguridad y ayuda',
    seoTitle: 'Teléfonos de emergencia en China, línea 12367 y pasaporte perdido (2026) — Go2China',
    seoDescription:
      'Teléfonos verificados (110 policía, 119 bomberos, 120 ambulancia), línea 24h NIA 12367 y qué hacer primero si pierdes tu pasaporte.',
    title: 'Números de emergencia en China, línea 12367 y pérdida de pasaporte',
    summary:
      'Guarda 110, 119 y 120, separa la línea migratoria 12367 y denuncia enseguida cualquier extravío de pasaporte.',
    verifiedAnswer:
      'En China continental marca 110 (policía), 119 (bomberos) y 120 (ambulancia). Para dudas de visado o estancia llama al 12367 de la NIA (24h, chino/inglés en China); NO es policía ni ambulancia. Si pierdes el pasaporte, acude de inmediato a la comisaría más cercana.',
    appliesTo: 'Todos los visitantes internacionales en China continental.',
    sources: [
      { label: 'China gov.cn: Emergencias y pérdida de pasaporte', url: 'https://english.www.gov.cn/2025special/bizexpatsinchina2025' },
      { label: 'NIA: Línea multilingue 12367 (24h)', url: 'https://www.nia.gov.cn/n1439376/c1439348/content.html' },
      { label: 'NIA: Información de línea de entrada/salida', url: 'https://www.nia.gov.cn/n794014/n794021/c1402193/content.html' },
    ],
    highRiskPolicy: true,
    sections: [
      {
        heading: '¿Qué números debes guardar antes de volar?',
        paragraphs: ['No uses el 12367 para urgencias médicas, delitos ni incendios.'],
        table: {
          caption: 'Líneas verificadas en China continental',
          headers: ['Número', 'Cuándo llamar', 'Distinción clave'],
          rows: [
            ['110', 'Policía (robo, agresión, pérdida)', 'Emergencia policial'],
            ['119', 'Bomberos', 'Emergencia incendio'],
            ['120', 'Ambulancia / urgencia médica', 'Emergencia médica'],
            ['12367', 'NIA: visados, estancia y entrada', '24h (chino/inglés); NO policía ni ambulancia'],
          ],
        },
      },
    ],
    faqs: [
      {
        q: '¿El 12367 atiende en inglés?',
        a: 'Sí, ofrece atención 24h en chino e inglés dentro de China.',
      },
      {
        q: '¿Puedo viajar en tren si perdí el pasaporte?',
        a: 'Sí, en taquilla puedes usar el certificado policial de pérdida o un documento consular temporal con visado/permiso válido.',
      },
      {
        q: '¿Por qué no aparecen direcciones fijas de embajadas?',
        a: 'Porque pueden cambiar sin aviso; guarda antes de volar el teléfono oficial de tu embajada o consulado.',
      },
    ],
  },
];
