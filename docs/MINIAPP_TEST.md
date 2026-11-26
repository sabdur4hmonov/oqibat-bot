# Mini App’ni Windows’da domensiz sinash

Telegram ichidagi sinov uchun BotFather’dan olingan test bot tokeni kerak.
O’z domeningizni sotib olish shart emas. Cloudflare Quick Tunnel vaqtincha
`trycloudflare.com` manzilini beradi. Brauzerda sahifa ochilishini tekshirish
uchun Telegram akkaunti kerak bo’lmaydi, profil va ballarni ko’rish uchun esa
ilovani Telegram ichidan oching. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

1. Alohida sinov botini sozlang. Windows PowerShell’da loyiha papkasiga kiring
   va cloudflared’ni o’rnating. Bu botning paketlariga qo’shilmaydi.

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
   winget install --id Cloudflare.cloudflared --exact
   ```

2. Yangi PowerShell oynasini ochib, tunnelni ishga tushiring. Chiqqan HTTPS
   manzilni ko’chiring. Oynani ochiq qoldiring.

   ```powershell
   cloudflared --version
   cloudflared tunnel --url http://127.0.0.1:8080
   ```

   Tunnel boshlanishida mahalliy bot hali o’chiq bo’lsa, URL vaqtincha 502
   berishi mumkin. Tunnel ochilmasa, Cloudflare yo’riqnomasidagi mahalliy
   cloudflared konfiguratsiyasi bo’yicha eslatmani tekshiring.
   [Cloudflared yuklab olish](https://developers.cloudflare.com/tunnel/downloads/)

3. Loyiha papkasidagi boshqa PowerShell oynasida `.env` ni oching.

   ```powershell
   notepad .env
   ```

   Shu qiymatlarni yozing. `abc-def.trycloudflare.com` o’rniga tunnel oynasidan
   olgan manzilni qo’ying va oxiriga `/webapp` qo’shing.

   ```dotenv
   ENVIRONMENT=development
   USE_WEBHOOK=false
   WEBHOOK_HOST=127.0.0.1
   WEBHOOK_PORT=8080
   WEBAPP_URL=https://abc-def.trycloudflare.com/webapp
   ```

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run.ps1
   ```

4. Uchinchi oynada HTTP tekshiruvlarini bajaring. O’zingizga berilgan tunnel
   nomini yozing. Sahifa uchun HTTP 200, sog’liq tekshiruvi uchun `status: ok`
   chiqishi kerak.

   ```powershell
   $TunnelUrl = 'https://abc-def.trycloudflare.com'
   Invoke-RestMethod "$TunnelUrl/healthz"
   (Invoke-WebRequest -UseBasicParsing "$TunnelUrl/webapp").StatusCode
   ```

5. Telegram’da botga `/start` yozib **Ilovani ochish** ni bosing. Profil,
   daraja va o’yin qoidalarini ko’ring. Guruhdagi `/help` tugmasini sinash
   uchun BotFather’dagi **Bot Settings → Configure Mini App → Main Mini App**
   bo’limida o’sha to’liq HTTPS URL’ni saqlang. Guruh a’zosi reytingini ochsin.
   Guruhdan chiqqan foydalanuvchi reytingni ko’ra olmasin.
   [Telegram Main Mini App](https://core.telegram.org/bots/webapps#launching-the-main-mini-app)

6. Sinov tugagach, bot va tunnelni Ctrl+C bilan to’xtating, `WEBAPP_URL=`
   qoldiring va BotFather’dagi vaqtinchalik Mini App sozlamasini o’chiring.
   Bot qayta ishga tushganda yangi `/start` va `/help` xabarlarida Mini App
   tugmasi chiqmaydi. Eski yuborilgan klaviaturalar Telegram chatida qolishi
   mumkin. Keyingi tunnel boshqa manzil oladi.
