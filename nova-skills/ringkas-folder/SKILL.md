---
name: ringkas-folder
description: Merangkum banyak dokumen sekaligus menjadi satu ringkasan utuh memakai map-reduce bertingkat dengan cache SHA-256 per file.
---

# Ringkas folder

1. Untuk alur cepat satu perintah (cari/telusuri file → opsional buka di File Explorer → baca seluruh isi tanpa batas 8 KB → rangkum), langsung panggil `doc_search_and_summarize`.
2. Untuk folder besar yang sudah terindeks dengan `doc_index` (berkas sensitif seperti `.env` dan `.key` otomatis dilewati), panggil `doc_summarize_folder`.
3. Berkas yang belum berubah otomatis memakai ringkasan cache SHA-256 sehingga hemat token.
4. Sajikan ringkasan keseluruhan di bagian atas diikuti poin singkat per dokumen dengan menyebut nama file sumber.
