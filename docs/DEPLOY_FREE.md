# 1 GB Linux VM’da lite rejimi

Bu yo’l bir dona bot jarayonini polling va SQLite bilan ishlatadi. O’yinlar,
vazifalar va reyting uchun domen kerak emas. Tayyor bo’lganda BotFather tokenini
`.env` ga kiritasiz. Mini App va webhook uchun keyingi bo’limga qarang.

## 1. VM tanlash

Rasmiy tariflar **2026-11-26** kuni tekshirildi. VM yaratishdan oldin akkauntingiz
konsolida tanlangan shakl, disk va tarmoq narxini yana ko’ring.

- **Oracle Cloud Always Free.** Compute → Instances → Create instance. Home region
  ichida **Always Free eligible** belgili `VM.Standard.E2.1.Micro` (1 GB RAM) va
  Ubuntu 24.04 LTS’ni tanlang. Oracle ikkita shunday VM va jami 200 GB Always Free
  blok xotirasiga ruxsat beradi. Bitta VM uchun standart boot disk yetarli.
  Public subnet va public IPv4 tanlang, SSH ochiq kalitingizni kiriting.
  Ba’zi zonalarda bo’sh joy topilmasligi mumkin. Oracle bekor turgan Always Free
  VM’ni qaytarib olishi mumkin. [Oracle Always Free resurslari](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- **Google Cloud Free Tier.** Billing akkaunti kerak. Compute Engine → VM instances
  → Create instance. `us-west1`, `us-central1` yoki `us-east1` ichida oddiy
  non-Spot `e2-micro`, Ubuntu 24.04 LTS va 30 GB yoki kichikroq **Standard
  persistent disk** (`pd-standard`) tanlang. Oylik bepul hisoblash vaqti bitta
  VM’ning oy bo’yi ishlashiga teng va mos instance’lar o’rtasida bo’linadi.
  Mos hududlardan oylik tashqi trafik limiti 1 GB, ayrim yo’nalishlar mustasno.
  [Google Free Tier limitlari](https://docs.cloud.google.com/free/docs/free-cloud-features?hl=en#compute)
- **Google tarmoq narxi.** Quyidagi oddiy SSH va internet yo’li uchun tashqi IPv4
  tanlasangiz, rasmiy jadval standart VM uchun oyiga bir soatni bepul ko’rsatadi,
  qolgan vaqt odatda 0,005 USD/soat. Cloud NAT ham alohida tariflanadi. Shuning
  uchun VM hisoblash limiti ichida ishlasa ham, bu Google sozlamasining hisobi
  nol bo’lmasligi mumkin. Billing → Budgets & alerts orqali ogohlantirish
  qo’ying va real tarifni konsolda tekshiring. [Google Cloud IPv4 va NAT tariflari](https://cloud.google.com/vpc/network-pricing#ipaddress)

## 2. Windows’dan ulanish

PowerShell’da OpenSSH mijozida kalit yarating. VM yaratishda faqat `.pub` fayl
mazmunini bering. Oracle Ubuntu odatda `ubuntu` loginidan foydalanadi. Google
Cloud’da loyiha SSH kirish usuliga qarab konsolda SSH kalitiga tegishli loginni
ishlating. Masalan, VM metadata SSH key bilan `.pub` oxiridagi izohni
`oqibatvm` qilib kiriting, so’ng shu nom bilan ulaning.

```powershell
New-Item -ItemType Directory -Path "$env:USERPROFILE/.ssh" -Force | Out-Null
ssh-keygen -t ed25519 -C oqibatvm -f "$env:USERPROFILE/.ssh/oqibat_vm"
Get-Content "$env:USERPROFILE/.ssh/oqibat_vm.pub"
$VmIp = 'VM_IP_MANZILI'
$VmUser = 'ubuntu'
ssh -i "$env:USERPROFILE/.ssh/oqibat_vm" "${VmUser}@${VmIp}"
```

Cloud firewall’da 22/TCP’ni o’z IP manzilingizdan oching. Polling uchun tashqi
80/443 kirish portlari kerak emas. Serverga Telegram va paket omborlariga
chiqish uchun DNS hamda HTTPS kerak.

## 3. Docker va loyiha

Quyidagi buyruqlar yangi Ubuntu 24.04 LTS serverida Docker Engine va Compose
plaginini o’rnatadi. [Docker Engine, Ubuntu](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository)

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker compose version
git clone https://github.com/sabdur4hmonov/oqibat-bot.git "$HOME/oqibat-bot"
cd "$HOME/oqibat-bot"
test -e .env || install -m 600 /dev/null .env
```

Windows’da loyiha papkasini oching va tekshirilgan `.env` ni SSH orqali ko’chiring.
Yuqoridagi `$VmUser` va `$VmIp` o’sha PowerShell oynasida saqlangan bo’lsin.
Tokenni buyruq satriga yozmang.

```powershell
scp -i "$env:USERPROFILE/.ssh/oqibat_vm" .env "${VmUser}@${VmIp}:oqibat-bot/.env"
```

Serverda fayl ruxsatini tekshiring. Windows’dagi bot ishlayotgan bo’lsa, Ctrl+C
bilan to’xtating. Bitta tokenni bir vaqtning o’zida ikki poller ishlatmasin.

```bash
cd "$HOME/oqibat-bot"
chmod 600 .env
sudo docker compose -f docker-compose.lite.yml config --quiet
sudo docker compose -f docker-compose.lite.yml up -d --build
sudo docker compose -f docker-compose.lite.yml ps
sudo docker compose -f docker-compose.lite.yml logs --tail 60 -f bot
```

Lite Compose faqat bot xizmatini ishga tushiradi va bazani doimiy
`oqibat-lite_sqlite_data` volume’ida saqlaydi. Bot SQLite WAL va 5 soniyalik
`busy_timeout` bilan ishlaydi. Sog’liq tekshiruvi konteyner ichida ishlaydi.
O’zgarishlarni olishdan oldin quyidagi zaxirani ishga tushiring, keyin serverda
`git pull --ff-only` va yana `sudo docker compose -f docker-compose.lite.yml up -d --build`
qiling. Volume’ni saqlang.

## 4. Har kuni SQLite zaxirasi

Quyidagi buyruq bot ishlayotgan vaqtda ham SQLite backup API orqali WAL’dagi
tasdiqlangan yozuvlar bilan birga izchil nusxa oladi. Yaxlitlik tekshiruvidan
o’tgan nusxa `/var/lib/oqibat/backups` ga tushadi. 14 kundan eski Oqibat
nusxalari muvaffaqiyatli backupdan keyin tozalanadi.

```bash
sudo docker compose -f docker-compose.lite.yml exec -T bot python scripts/backup_sqlite.py /var/lib/oqibat/oqibat.db /var/lib/oqibat/backups
sudo crontab -e
```

Root crontab’iga quyidagi qatorni qo’shing. `VM_LOGIN` o’rniga VM foydalanuvchisini
yozing. Bu server vaqtida har kuni soat 03:15 da ishlaydi.

```cron
15 3 * * * cd /home/VM_LOGIN/oqibat-bot && /usr/bin/docker compose -f docker-compose.lite.yml exec -T bot python scripts/backup_sqlite.py /var/lib/oqibat/oqibat.db /var/lib/oqibat/backups
```

Vaqti-vaqti bilan nusxani VM’dan tashqariga ko’chiring. Serverda avval himoyalangan
`backups` papka yarating, so’ng oxirgi fayl nomini ko’rib, faqat uni ko’chiring.

```bash
sudo docker compose -f docker-compose.lite.yml exec -T bot ls -t /var/lib/oqibat/backups
install -d -m 700 backups
sudo docker compose -f docker-compose.lite.yml cp bot:/var/lib/oqibat/backups/FAYL_NOMI ./backups/
sudo chown "$(id -u):$(id -g)" "./backups/FAYL_NOMI"
chmod 600 "./backups/FAYL_NOMI"
```

Windows’da `scp -i "$env:USERPROFILE/.ssh/oqibat_vm" "${VmUser}@${VmIp}:oqibat-bot/backups/FAYL_NOMI" .`
qilib nusxani xususiy papkaga oling. Tiklashdan oldin alohida nusxada
`PRAGMA quick_check` va `python -m bot --check` bilan sxemani tekshiring.
Ishlab turgan bazani almashtirishdan oldin botni to’xtating va joriy baza,
`-wal` va `-shm` fayllarini birga alohida joyga saqlang.

## 5. Docker ishlatmasangiz

[README’dagi systemd tayyorlash qadamlari](../README.md#linux-serverda-systemd-compose-orniga)
orqali Ubuntu’da `oqibat` xizmat foydalanuvchisi, `/opt/oqibat-bot` va Python
3.12 virtual muhitini yarating. O’sha qo’llanmadagi PostgreSQL va HTTPS sozlamalari
bu variantda kerak emas. `.env` fayli `oqibat` foydalanuvchisiga o’qiladigan
`0600` bo’lsin. Lite unit baza yo’li va polling parametrlarini o’zi beradi.

```bash
sudo install -m 644 /opt/oqibat-bot/deploy/oqibat-lite.service /etc/systemd/system/oqibat-lite.service
sudo systemctl daemon-reload
sudo systemctl enable --now oqibat-lite.service
sudo journalctl -u oqibat-lite.service -n 60 -f
```

Kundalik cron uchun ishga tushiriladigan buyruqni
`sudo -u oqibat /opt/oqibat-bot/.venv/bin/python /opt/oqibat-bot/scripts/backup_sqlite.py /var/lib/oqibat/oqibat.db /var/lib/oqibat/backups`
bilan almashtiring.

## 6. Keyin PostgreSQL, domen va Mini App

Lite volume’dan tashqariga tekshirilgan SQLite nusxasini oling. Mavjud guruh va
ballarni ko’chirish kerak bo’lsa, PostgreSQL’ga alohida sinov importi qiling va
yozuvlar sonini solishtiring. Compose almashtirilganda SQLite ma’lumotlari
avtomatik ko’chmaydi. Doimiy domen tayyor bo’lganda lite botni to’xtating va
[README’dagi PostgreSQL/HTTPS yo’li](../README.md#https-bilan-ishga-tushirish-caddy-profili-17-bosqich)
orqali yangi tizimni ishga tushiring. Domen, webhook, Mini App va healthz’ni
o’sha qo’llanma bo’yicha tekshiring.

## 7. Mahalliy RAM o’lchovi

2026-11-26 kuni Linux Docker konteyneriga 1 GiB xotira chegarasi qo’yildi.
1 000 ta sun’iy guruh va har biriga bitta qo’shilgan a’zo bilan bot xizmatlari
yuklanganda Python jarayoni **205.0 MiB RSS**, ikki scheduler tick’idan keyin
**211.2 MiB RSS** ishlatdi. O’lchangan cho’qqi ham **211.2 MiB** bo’ldi.
Tick’lar jami 3 000 ta simulyatsiya yozuvini taxminan 1,23 va 1,46 soniyada
ko’rib chiqdi.

```bash
sudo docker build -t oqibat-lite-benchmark .
sudo docker run --rm --network none --memory 1g oqibat-lite-benchmark python scripts/simulate_load.py --lite --chats 1000 --ticks 2
```

RSS Linux’dagi `/proc/self/status` dan olindi. Sinov o’zining vaqtinchalik
SQLite bazasini yaratadi. Bu o’lchovga Linux, Docker, jonli Telegram trafigi,
rasm generatsiyasi yoki katta chatlar qo’shilmagan. VM’da haqiqiy xotira
sarfi va bo’sh diskni `free -h`, `df -h` va `sudo docker stats` bilan kuzating.
