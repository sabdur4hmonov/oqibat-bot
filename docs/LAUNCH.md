# Oqibat | Davrakash — birinchi 5 guruhgacha

Rejadagi Telegram username **OqibatDavraBot**, Instagram **@oqibat.davra**,
domen **oqibat.com**. Nomlar band bo’lsa, BotFather yoki Instagram’dagi haqiqiy
nomdan foydalaning. Qabul qilingan nomlarni `.env` ga yozing. Ishga tushirishning
birinchi bosqichi polling bilan ishlaydi va domen talab qilmaydi.

## 1. BotFather va mahalliy sozlash

- [ ] Telegram’dagi rasmiy **@BotFather** ga `/newbot` yuboring. Ko’rinadigan nom
  sifatida **Oqibat | Davrakash** kiriting va bo’sh username tanlang. Tokenni faqat
  o’zingizda saqlang.
- [ ] `/setuserpic` orqali botni tanlang va 640×640
  [bot-avatar.png](brand/bot-avatar.png) rasmini yuboring.
- [ ] `/setjoingroups` orqali botni guruhga qo’shishga ruxsat bering. Bot guruhda
  admin sifatida ishlaydi. BotFather’dagi privacy rejimini o’chirish shart emas.
  Sinov guruhiga qo’shganda xabarlarni o’chirish, pin va kerak bo’lsa a’zoni
  cheklash huquqlarini bering. [Telegram bot sozlamalari](https://core.telegram.org/bots/features#botfather)
- [ ] Windows’da [Tez boshlash](../README.md#tez-boshlash) bo’yicha `setup.ps1` ni
  bajaring. Token, o’zingizning raqamli Telegram ID’ingiz va Instagram nomini
  kiriting. `BOT_USERNAME` BotFather bergan nomga mosligini tekshiring.
- [ ] `.env` da `USE_WEBHOOK=false` va `WEBAPP_URL=` qoldiring. `run.ps1` ni
  bajaring va botga `/start` yozing. Profil nomi, ta’rifi, shiori va Instagram
  nomi ko’rinsin. Guruhga qo’shish tugmasi ochilsin.

## 2. Sinov guruhi

- [ ] Uch kishi uchun yopiq guruh oching. Botni admin qiling, uch bosqichli
  sozlashni o’ting. Har kishi `/qoshilish` ni bosing.
- [ ] Bot egasi guruhda `/selftest` yozsin. Hisobotni ko’ring, xato chiqsa
  avval botning admin huquqlarini, keyin jurnalni tekshiring.
- [ ] `/tezrejim on` qiling va [LIVE_TEST.md](LIVE_TEST.md) bo’yicha o’yinlar,
  vazifa, reyting va Story tugmasini sinang. Ko’proq odam talab qiladigan
  o’yinlarga ro’yxatda ko’rsatilgan odamlarni qo’shing.
- [ ] Reklamani sinang (faqat sinov guruhlari faol turganda): botga shaxsiy
  chatda rasm + izoh yuboring, o’sha xabarga javob qilib
  `/elon Batafsil | https://t.me/oqibatdavra` yozing. Bot reklamani tugmasi bilan
  ko’rsatadi. Avval **Bekor** ni, keyin **Yuborish** ni sinang. Guruhga xuddi
  shu rasm va tugma kelsin, shaxsiyga yakuniy hisobot kelsin. Guruhda o’yin
  ketayotgan bo’lsa, reklama o’yin tugagach keladi.
- [ ] Sinov tugagach `/tezrejim off` yozing. Windows botni to’xtating.

## 3. Bepul yoki kichik server

- [ ] [DEPLOY_FREE.md](DEPLOY_FREE.md) bo’yicha VM tanlang, Windows’dan
  SSH bilan ulaning va Docker o’rnating. Tarif va tarmoq narxini konsolda
  tekshiring.
- [ ] `.env` ni SCP orqali yuboring va lite Compose’ni yoqing. Loglarda baza
  ko’chishi va pollingni ko’ring. Compose `ps` natijasida bot sog’lom
  bo’lgach, Telegram’da yana `/start` va `/oyinlar` ni sinang.

## 4. Domen va Mini App tayyor bo’lganda

- [ ] Domen xarididan oldin Mini App kerak bo’lsa,
  [MINIAPP_TEST.md](MINIAPP_TEST.md) orqali vaqtinchalik HTTPS manzilida sinang.
- [ ] Doimiy domen tayyor bo’lganda DNS A yozuvi, 80/443 portlari, PostgreSQL
  va Caddy’ni [README’dagi HTTPS qo’llanmasi](../README.md#https-bilan-ishga-tushirish-caddy-profili-17-bosqich)
  bo’yicha sozlang. `/healthz` va webhook ma’lumotini tekshiring.
- [ ] BotFather’da haqiqiy HTTPS `/webapp` manzilini Main Mini App sifatida
  kiriting. Shaxsiy va guruh tugmalari ishlasin. Domen keyinga qolsa, guruhlarni
  lite polling’da ochib, bu bandga keyin qaytish mumkin.
- [ ] Mini App ishlagach «Kun so’zi», «Guruhga qo’shish» va «Story’ga ulashish»
  tugmalarini telefonda sinang. Instagram bio’siga
  `https://t.me/DavrakashUzBot?start=ig` havolasini qo’ying — `/stats` da «ig»
  manbasi ko’rinadi.

## 5. Zaxira va birinchi guruhlar

- [ ] [SQLite zaxirasi](DEPLOY_FREE.md#4-har-kuni-sqlite-zaxirasi) yoki
  [PostgreSQL zaxirasi](../README.md#zaxira-nusxa-yangilash-va-qaytarish)
  jadvalini yoqing. Birinchi nusxani VM’dan tashqariga oling va alohida
  bazada tiklab ko’ring.
- [ ] Birinchi guruh egasiga bot havolasini bering. Birga qo’shing, admin
  qiling va buyruq menyusidan **/oyinlar** ni tanlang.
  `/tezrejim` o’chiq bo’lsin. Birinchi kunlik post va o’yin natijasini ko’ring.
- [ ] Keyingi to’rtta guruhni navbat bilan qo’shing. Har birida admin huquqi,
  `/qoshilish`, o’yin va kundalik sozlamani tekshiring. Shaxsiy `/stats`
  hisobotida faol guruhlar va navbatni ko’ring.
- [ ] Instagram profil rasmini va birinchi postlarni [brend rasmlaridan](brand/README.md)
  tanlang. Bot havolasini bio’ga qo’ying va Story’ni joylang. Haftalik g’oliblar
  namunasida sinov ismlari bor. Haqiqiy natijani ulashishdan oldin ishtirokchilardan
  rozilik oling.
