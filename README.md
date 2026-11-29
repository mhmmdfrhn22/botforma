# IDX Signal Bot

Bot pemindai **semua saham BEI (843 kode)** yang kirim sinyal **BUY / SELL / WAIT** ke Telegram, lengkap dengan entry, SL, TP, jumlah lot, dan alasan teknikalnya. Jalan otomatis di GitHub Actions, tanpa server, tanpa biaya.

```
🟢 BOOM 465 (+8,0%) · skor 7/10
Entry 465 · SL 452 (−2,8%)
TP1 492 (+5,8%) · TP2 505 (+8,6%)
Lot 38 (risiko Rp49rb) · all-in 53 lot (risiko Rp69rb)
✅ Tembus high 20 hari (431)
✅ Volume 4,1x rata-rata
✅ EMA5 > EMA20 > EMA50
...
```

## Jadwal kiriman (hari bursa)

| Jam WIB | Isi |
|---|---|
| 08.30 | **Watchlist pagi**: kondisi pasar (berapa saham naik vs turun, jumlah sinyal BUY per preset), top kandidat tiap preset dari data penutupan kemarin, status portofolio |
| 09.05 – 15.50, tiap 15 menit | **Sinyal BUY baru** saat market jalan (pakai harga & volume live), plus alert portofolio (kena SL/TP, tren patah) |
| 16.15 | **Ringkasan penutupan**: kandidat untuk besok + status portofolio |
| Sabtu 10.00 | **Backtest mingguan** ke Telegram |

Satu saham hanya di-alert sekali per hari per preset, jadi tidak spam.

## Cara kerja skor

Tiap preset adalah kumpulan aturan teknikal. Tiap aturan memberi poin **+** (mendukung beli), **−** (melawan), atau **0**, dikali bobotnya, lalu dijumlah:

- **BUY** → skor ≥ threshold BUY **dan** lolos filter (likuiditas, harga minimum, volatilitas)
- **SELL** → skor ≤ threshold SELL (teknikal sudah rusak; kalau pegang, pertimbangkan keluar)
- **WAIT** → di antaranya

SL dihitung dari ATR (seberapa liar saham itu biasanya bergerak), dibatasi persentase minimum/maksimum, lalu dibulatkan ke fraksi harga BEI. TP = kelipatan jarak SL (R). Lot dihitung supaya rugi kalau kena SL ≈ `risk_per_trade`; versi all-in ikut ditampilkan.

### 3 preset bawaan

| Preset | Untuk apa | Aturan utama | BUY kalau skor ≥ |
|---|---|---|---|
| `momentum5` **Momentum 5%** | Daytrade saham liar yang bisa jalan 5%+ sehari. Hanya saham dengan ATR ≥ 3,5% dan nilai transaksi ≥ Rp5 M/hari | Tembus high 20 hari, volume meledak, EMA berjejer naik, RSI kuat tapi belum gila, MACD naik, ADX tren, tutup dekat high. Minus kalau Stochastic > 95 | 7 dari 10 |
| `swing_trend` **Swing Tren** | Tahan 2–10 hari di saham yang sedang uptrend | MA berjejer (EMA20 > EMA50 > SMA200), pullback ke EMA20, RSI sehat, MACD naik, candle hijau | 6 dari 9 |
| `rebound` **Rebound** | Pantulan dari oversold | RSI baru naik dari bawah 30, Stochastic cross up dari bawah 25, tutup di atas EMA5, candle hijau, volume naik | 5 dari 8 |

Semua bisa diubah di `config/presets.yaml` (bobot, parameter, threshold, aturan exit). Daftar aturan yang tersedia dan artinya ada di komentar file itu. Mau bikin preset baru: salin satu blok, ganti nama, lalu tambahkan namanya ke `presets_enabled` di `config/settings.yaml`.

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
4. Tes manual: **Actions → IDX Signals → Run workflow**, pilih mode `premarket`, centang `force`. Dalam 2–3 menit pesan masuk ke Telegram.
5. Jalankan juga **Actions → Backtest → Run workflow** sekali supaya kamu tahu seberapa bagus preset di data asli (lihat bagian Backtest).

### Repo publik atau privat?
GitHub Actions gratis **tanpa batas** untuk repo publik, dan **2.000 menit/bulan** untuk repo privat. Bot ini kira-kira makan 2–3 menit per jalan × 30 jalan per hari bursa ≈ **1.300–2.000 menit/bulan**, mepet dengan kuota privat.

- **Publik (paling aman soal kuota):** token tetap aman di Secrets. Taruh portofolio di secret `PORTFOLIO_YAML` dan kosongkan `config/portfolio.yaml` (`positions: []`). Catatan: GitHub mematikan jadwal otomatis kalau repo publik tidak ada aktivitas 60 hari; cukup commit kecil atau klik "Enable" lagi.
- **Privat:** pantau di Settings → Billing. Kalau mendekati batas, ubah interval jadi 30 menit: di `.github/workflows/signals.yml` ganti `"5,20,35,50 2-8 * * 1-5"` jadi `"5,35 2-8 * * 1-5"`.

## Yang perlu kamu tahu

- **Data dari Yahoo Finance** (gratis). Harga BEI di Yahoo bisa telat beberapa menit dari Stockbit, jadi selalu cek harga di Stockbit sebelum klik beli. Entry di pesan adalah harga saat scan.
- **Jadwal GitHub bisa molor** 5–20 menit saat server GitHub sibuk, kadang satu jadwal terlewat. Untuk daytrade yang butuh detik-detik, ini alat penyaring, bukan pengganti melihat chart.
- **Libur bursa:** sinyal intraday dan ringkasan sore otomatis diam kalau tidak ada candle hari itu. Watchlist pagi jalan sebelum bursa buka jadi tidak bisa mendeteksi libur sendiri; isi tanggal libur di `holidays` di `config/settings.yaml` supaya ikut diam.
- **Saham baru IPO / kode baru:** tambahkan ke `config/tickers.txt`. Saham dengan histori < 60 hari dilewati (indikatornya belum valid).

## Ubah pengaturan

| File | Isi |
|---|---|
| `config/settings.yaml` | Modal, risiko per transaksi, fee, preset aktif, jumlah alert, jam bursa, libur |
| `config/presets.yaml` | Aturan, bobot, threshold, filter, dan SL/TP tiap preset |
| `config/portfolio.yaml` | Saham yang kamu pegang (harga rata-rata, lot, SL/TP opsional) |
| `config/tickers.txt` | Daftar saham yang dipindai |

Ubah file → commit → berlaku di jadwal berikutnya.

## Backtest

```bash
python -m idxbot.backtest                                   # 3 tahun, gaya daytrade, semua preset
python -m idxbot.backtest --style swing --hold 5            # tahan maksimal 5 hari
python -m idxbot.backtest --presets momentum5 --period 5y
```

Simulasinya: sinyal muncul di penutupan hari H → beli di **open H+1** → keluar di SL, TP1, atau close (daytrade) / maksimal N hari (swing). Kalau dalam satu hari low menyentuh SL dan high menyentuh TP, dianggap **kena SL duluan** (asumsi paling pesimis). Fee Stockbit ikut dihitung.

Cara baca laporannya:
- Bandingkan baris threshold dengan baris **Baseline** (beli semua saham yang lolos filter tanpa lihat skor). Kalau preset tidak lebih baik dari baseline, skornya belum memberi keunggulan dan perlu diubah.
- Lihat threshold mana yang **rata-rata net per trade** paling tinggi dengan jumlah transaksi masih cukup banyak, lalu pasang angka itu di `presets.yaml`.
- Baris **Aturan 1 saham/hari, all-in** = simulasi kalau tiap hari kamu hanya beli satu saham dengan skor tertinggi, all-in modal 2,5 jt, bunga berbunga. Perhatikan *drawdown*-nya: itu penurunan modal terdalam yang harus kamu tahan secara mental.
- Backtest ini menguji pola "sinyal sore, beli besok pagi" (watchlist 08.30). Sinyal intraday masuk di tengah hari di harga yang berbeda, jadi hasil nyatanya bisa beda.

## Jalan di laptop (opsional)

```bash
pip install -r requirements.txt
python -m idxbot.run --mode premarket --force --dry-run     # cetak ke layar, tidak kirim Telegram
python -m idxbot.run --mode intraday --tickers BUMI,DEWA,ANTM --force
python -m idxbot.run --mode scan                            # simpan semua hasil ke output/*.csv
python -m pytest -q                                         # tes (tanpa internet)
```

Hasil lengkap tiap scan (skor semua saham, semua preset) tersimpan di `output/signals_*.csv`. Di GitHub, file ini bisa diunduh dari halaman run (bagian Artifacts).

## Struktur kode

```
idxbot/
  indicators.py  EMA, SMA, RSI, MACD, Stochastic, ATR, ADX, volume pace
  scoring.py     aturan, preset, skor, SL/TP, lot
  engine.py      jalankan semua preset ke semua saham
  run.py         alur intraday / premarket / close
  portfolio.py   alert untuk saham yang dipegang
  report.py      format pesan Telegram
  backtest.py    uji preset ke data historis
  data.py        unduh data Yahoo per kelompok
  session.py     jam bursa WIB
  state.py       catatan anti-spam harian
```
