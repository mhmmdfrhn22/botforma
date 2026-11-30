# IDX Signal Bot

Bot pemindai **semua saham BEI (843 kode)** yang kirim sinyal trading ke Telegram. Jalan otomatis di GitHub Actions, tanpa server, tanpa biaya.

Strateginya **bukan tebakan**: dipilih dari uji data asli 5 tahun (Nov 2021 – Nov 2026, data Yahoo yang dicocokkan dengan data resmi IDX), setelah fee Stockbit.

## Dua strategi

### 🔻 Gap Down Rebound (daytrade)
Saham likuid yang **kemarin turun minimal 3%** lalu pagi ini **dibuka turun 4–14%**. Pembukaan BEI sering "kebanting" oleh order panik di pre-opening, lalu memantul di sesi reguler.

- **Beli:** pasang beli otomatis di **trigger = harga open + 1%**, maksimal open + 2%. Tidak kena trigger = tidak beli.
- **Jual:** sebelum penutupan hari itu (15.45–15.50). **SL 8%** di bawah harga beli.
- **Backtest (beli di open + 1%):** 2.304 transaksi, menang 54%, rata-rata **+2,3% per transaksi** setelah fee (median +0,8%). Tiap tahun di atas +2%: 2022 +2,1% · 2023 +2,9% · 2024 +3,5% · 2025 +2,1% · 2026 +2,0%.
- Harga beli menentukan: beli di open + 2% tinggal +1,4%, open + 3% tinggal +0,6%.
- Kalau ada beberapa sinyal sekaligus, yang dibuka turun paling dalam hasilnya paling bagus (top-1 per hari: +3,4% di 2022–2024, +1,5% di 2025–2026).

### 🌙 BSJP (beli sore jual pagi)
Saham likuid yang hari ini **naik 7–30% tapi tidak tutup di harga tertinggi** (bukan ARA terkunci, jadi masih bisa dibeli).

- **Beli:** di harga penutupan (pre-closing 15.50–16.00 atau post-trading 16.01–16.15).
- **Jual:** besok di pembukaan (pre-opening 08.45–08.58). Jangan ditahan: dari open ke close rata-rata justru turun.
- **Backtest:** 6.268 transaksi, menang 55%, rata-rata **+0,27% per transaksi** setelah fee. Tipis tapi positif tiap tahun.

### Yang tidak lolos uji
Preset skor teknikal (breakout + volume + EMA + RSI + MACD, beli besok pagi) **rugi** di data asli: rata-rata −0,8% sampai −1,3% per transaksi, makin tinggi skor makin rugi. Pola di BEI: saham yang naik kencang biasanya naik lagi di **pembukaan** besoknya, lalu dijual sepanjang hari. Jadi beli di pagi hari setelah sinyal = beli di puncak. Preset ini dimatikan (`presets_enabled: []`), filenya tetap ada di `config/presets.yaml` untuk eksperimen.

## Jadwal kiriman (hari bursa)

| Jam WIB | Isi |
|---|---|
| 08.20 | **Pagi**: BSJP kemarin yang dijual di pembukaan, **daftar pantau Gap Down**, status portofolio |
| 09.05 – 09.50, tiap 15 menit | Notif cadangan Gap Down Rebound (zona beli, SL, lot) |
| 10.05 – 14.05, tiap jam | Alert portofolio (kena SL/TP, tren patah, balik modal) |
| 15.25 | **Kandidat BSJP** + pengingat jual posisi Gap Down |
| 16.15 | **Rekap**: hasil tiap sinyal hari ini kalau diikuti (sudah termasuk fee) |
| Sabtu 10.00 | Backtest mingguan ke Telegram |

Satu saham hanya dikirim sekali per hari, jadi tidak spam.

## Cara eksekusi di Stockbit

**Gap Down Rebound.** Data bot telat ±15–30 menit, dan backtest menunjukkan harga beli sangat menentukan (beli di open+1%: +2,6%/trade · open+2%: +1,8% · open+3%: +1,1% · open+5%: −0,4%). Jadi jangan menunggu notif bot:
1. Jam 08.30 bot kirim **daftar pantau, urut peluang tertinggi**: saham likuid yang kemarin turun ≥3%, yang turun paling dalam di atas. ⭐ = turun ≥5% (sekitar 1 dari 9 jadi sinyal besoknya; tanpa ⭐ sekitar 1 dari 50). Tiap saham ditulis zona open-nya dan cara beli dalam tick, misalnya "Sinyal kalau buka 4.970–5.525 → beli open +3 tick (maks +4 tick)".
2. Jam 09.00 buka **Top Losers** di Stockbit (real-time). Saham dari daftar yang dibuka di zona = sinyal.
3. Pasang **Auto Order → Price Trigger** beli di **open + tick** sesuai daftar (≈ +1%). Jangan beli di atas batas maks (≈ +2%).
4. Setelah beli, pasang **Stop Loss** 8% di bawah harga beli. Jual sebelum 15.50, jangan dibawa menginap (bot mengingatkan jam 15.40).
5. Notif bot (±09.20) jadi cadangan: isinya zona beli, SL, lot, dan tanda ❌ kalau harga di data bot sudah lewat batas.

**BSJP** (pesan jam 15.40):
1. Antre beli di pre-closing (15.50–16.00) di harga sekitar harga terakhir, atau di post-trading (16.01–16.15) di harga penutupan.
2. Besok pagi, pasang jual di pre-opening (08.45–08.58). Bot mengingatkan jam 08.30.

Jumlah lot di pesan: **all-in** dari `capital`, dan **versi aman** supaya rugi kalau kena SL ≈ `risk_per_trade`.

## Setup (sekitar 15 menit)

### 1. Bikin bot Telegram
1. Buka Telegram, chat **@BotFather**, kirim `/newbot`, ikuti instruksinya. Simpan **token** yang diberikan.
2. Buka bot barumu, tekan **Start**, kirim pesan apa saja (misal "halo").
3. Cari chat id kamu:
   ```bash
   pip install -r requirements.txt
   export TELEGRAM_BOT_TOKEN="token-dari-botfather"     # Windows PowerShell: $env:TELEGRAM_BOT_TOKEN="..."
   python -m idxbot.telegram_setup
   ```
   Catat angka chat id yang muncul. Mau kirim ke grup? Masukkan bot ke grup, kirim pesan di grup, jalankan lagi perintah di atas (id grup diawali `-`).
4. Tes: `export TELEGRAM_CHAT_ID="angka-tadi"` lalu `python -m idxbot.telegram_setup --test`.

### 2. Upload ke GitHub
1. Buat repo baru di GitHub, upload seluruh isi folder ini (termasuk folder `.github`).
2. **Settings → Secrets and variables → Actions → New repository secret**, isi:
   - `TELEGRAM_BOT_TOKEN` = token bot
   - `TELEGRAM_CHAT_ID` = chat id (boleh beberapa, pisahkan koma)
   - `PORTFOLIO_YAML` (opsional) = isi portofolio, format sama seperti `config/portfolio.yaml`. Kalau diisi, ini yang dipakai, jadi isi portofolio tidak perlu ada di repo.
3. Tab **Actions** → aktifkan workflow kalau diminta.
4. Tes manual: **Actions → IDX Signals → Run workflow**, pilih mode `bsjp` atau `close`, centang `force`. Dalam 2–3 menit pesan masuk ke Telegram.
5. Jalankan juga **Actions → Backtest → Run workflow** sekali supaya kamu tahu seberapa bagus preset di data asli (lihat bagian Backtest).

### Repo publik atau privat?
GitHub Actions gratis **tanpa batas** untuk repo publik, dan **2.000 menit/bulan** untuk repo privat. Bot ini jalan 12 kali per hari bursa × 2–3 menit ≈ **600–800 menit/bulan**, masih muat di kuota privat.

- **Publik (paling aman soal kuota):** token tetap aman di Secrets. Taruh portofolio di secret `PORTFOLIO_YAML` dan kosongkan `config/portfolio.yaml` (`positions: []`). Catatan: GitHub mematikan jadwal otomatis kalau repo publik tidak ada aktivitas 60 hari; cukup commit kecil atau klik "Enable" lagi.
- **Privat:** aman untuk jadwal sekarang. Pantau di Settings → Billing kalau kamu menambah jadwal.

## Jadwal tepat waktu dengan cron-job.org (disarankan)

Jadwal bawaan GitHub sering **telat puluhan menit sampai berjam-jam, atau tidak jalan sama sekali**, terutama di pagi hari Asia (UTC 00–08) dan untuk repo baru. Jadwal di `signals.yml` sekarang hanya cadangan. Pemicu utama yang tepat waktu: [cron-job.org](https://cron-job.org) (gratis) yang memanggil GitHub tepat di menitnya.

**1. Bikin token khusus (sekali saja)**
GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token:
- Repository access: **Only select repositories** → `botforma`
- Permissions → Repository permissions → **Actions: Read and write** (yang lain biarkan)
- Expiration: 1 tahun. Salin tokennya (hanya muncul sekali).

Token ini cuma bisa menjalankan workflow di repo `botforma`, tidak bisa apa-apa lagi.

**2. Buat 5 job di cron-job.org** (daftar gratis → Create cronjob). Semua job isinya sama, kecuali jadwal dan kata `mode`:

- URL: `https://api.github.com/repos/mhmmdfrhn22/botforma/actions/workflows/signals.yml/dispatches`
- Tab Advanced → Request method: **POST**
- Headers:
  - `Authorization` = `Bearer TOKEN_KAMU`
  - `Accept` = `application/vnd.github+json`
  - `Content-Type` = `application/json`
- Request body: `{"ref":"main","inputs":{"mode":"premarket"}}` (ganti `premarket` sesuai tabel)
- Time zone: **Asia/Jakarta**, hari Senin–Jumat

| Job | Jam (WIB) | mode |
|---|---|---|
| Pagi | 08.20 | `premarket` |
| Gap Down | 09.05, 09.20, 09.35, 09.50 | `intraday` |
| Portofolio | tiap jam 10.05–15.05 | `intraday` |
| BSJP | 15.25 | `bsjp` |
| Rekap | 16.15 | `close` |

Kalau berhasil, cron-job.org menunjukkan status **204**. Jadwal GitHub yang ikut jalan tidak bikin pesan dobel: pesan pagi, BSJP, dan rekap hanya terkirim sekali per hari, dan pesan yang sudah basi (misalnya BSJP yang baru jalan malam hari) otomatis tidak dikirim.

## Yang perlu kamu tahu

- **Data dari Yahoo Finance** (gratis), sudah dicek cocok dengan data resmi IDX. Harga live-nya telat ±10–15 menit, ditambah jadwal GitHub yang bisa molor. Karena itu eksekusi Gap Down pakai Top Losers Stockbit jam 09.00, notif bot hanya cadangan. Selalu cek harga di Stockbit sebelum beli.
- **Jadwal GitHub tidak bisa diandalkan** (lihat bagian cron-job.org di atas).
- **Backtest bukan jaminan.** Edge Gap Down mengecil di 2025–2026 (+1,3–1,6%) dibanding 2022–2024 (+2,3–3,6%). Rekap 16.15 dan backtest mingguan memperlihatkan kalau edge-nya mulai hilang.
- **Libur bursa:** sinyal intraday dan ringkasan sore otomatis diam kalau tidak ada candle hari itu. Pesan pagi jalan sebelum bursa buka jadi tidak bisa mendeteksi libur sendiri; isi tanggal libur di `holidays` di `config/settings.yaml` supaya ikut diam.
- **Saham baru IPO / kode baru:** tambahkan ke `config/tickers.txt`. Saham dengan histori < 60 hari dilewati (indikatornya belum valid).

## Ubah pengaturan

| File | Isi |
|---|---|
| `config/strategies.yaml` | Parameter Gap Down Rebound & BSJP (batas gap, trigger, SL, likuiditas, jam) |
| `config/settings.yaml` | Modal, risiko per transaksi, fee, jam bursa, libur, preset skor aktif |
| `config/presets.yaml` | Preset skor teknikal (dimatikan karena rugi di backtest) |
| `config/portfolio.yaml` | Saham yang kamu pegang (harga rata-rata, lot, SL/TP opsional) |
| `config/tickers.txt` | Daftar saham yang dipindai |

Ubah file → commit → berlaku di jadwal berikutnya.

## Backtest

```bash
python -m idxbot.backtest                           # 5 tahun, kedua strategi
python -m idxbot.backtest --presets momentum5       # ikut uji preset skor
```

- **Gap Down Rebound:** beli di trigger (open + 1%, dibulatkan ke fraksi harga) hanya kalau high hari itu menyentuh trigger; keluar di SL kalau low menyentuh SL (dianggap kena duluan), selain itu di close.
- **BSJP:** beli di close hari sinyal, jual di open hari berikutnya.
- Fee Stockbit (beli 0,15%, jual 0,25%) ikut dihitung. Daftar saham = yang listing sekarang (saham yang sudah delisting tidak ikut).
- Hasil per transaksi tersimpan di `output/bt_trades_*.csv` (unduh dari Artifacts di halaman run).

## Jalan di laptop (opsional)

```bash
pip install -r requirements.txt
python -m idxbot.run --mode bsjp --force --dry-run          # cetak ke layar, tidak kirim Telegram
python -m idxbot.run --mode scan --force                    # semua sinyal dari bar terakhir
python -m pytest -q                                         # tes (tanpa internet)
```


## Struktur kode

```
idxbot/
  indicators.py  EMA, SMA, RSI, MACD, Stochastic, ATR, ADX, volume pace
  strategies.py  Gap Down Rebound & BSJP (sinyal live + backtest)
  scoring.py     preset skor teknikal (opsional)
  engine.py      jalankan semua preset ke semua saham
  run.py         alur premarket / intraday / bsjp / close
  portfolio.py   alert untuk saham yang dipegang
  report.py      format pesan Telegram
  backtest.py    uji strategi & preset ke data historis
  data.py        unduh data Yahoo per kelompok
  session.py     jam bursa WIB
  state.py       catatan anti-spam harian
```
