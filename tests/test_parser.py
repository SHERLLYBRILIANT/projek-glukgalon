import pytest

from app.parser import angka_ambigu, kenali_perintah, parse_ubah_sederhana


@pytest.mark.parametrize("teks,nomor", [
    ("sudah 7", [7]), ("sudah tujuh", [7]), ("sudah 7, 8", [7, 8]),
    ("sudah tujuh dan delapan", [7, 8]), ("Sudah diantar #12", [12]), ("sdh 3", [3]),
])
def test_sudah_valid(teks, nomor):
    cmd = kenali_perintah(teks)
    assert cmd.jenis == "sudah" and cmd.nomor == nomor


@pytest.mark.parametrize("teks", [
    "sudah dibayar sherlly 5, 3 kos pb le mineral",
    "sherlly sudah bayar dua aqua kamar 5 kos melati",
    "sudah lunas dina kamar 2 kos anggrek 1 aqua",
    "sudah 2 aqua kamar 5 kos melati sherlly",
])
def test_jebakan_sudah_tetap_pesanan(teks):
    assert kenali_perintah(teks).jenis == "pesanan"


def test_sudah_tanpa_nomor():
    cmd = kenali_perintah("sudah")
    assert cmd.jenis == "format_salah" and cmd.perintah_asal == "sudah"


@pytest.mark.parametrize("teks,nomor,sisa", [
    ("ubah 7 kamar 8 jumlah 3", 7, "kamar 8 jumlah 3"),
    ("ubah tujuh merk aqua", 7, "merk aqua"),
    ("ubah dua belas nama dina", 12, "nama dina"),
    ("Ubah #7: kamar delapan", 7, "kamar delapan"),
    ("ubah pesanan 7 jadi 2 aqua", 7, "jadi 2 aqua"),
])
def test_ubah(teks, nomor, sisa):
    cmd = kenali_perintah(teks)
    assert cmd.jenis == "ubah" and cmd.nomor == [nomor] and cmd.sisa == sisa


def test_parse_ubah_sederhana_terbilang():
    assert parse_ubah_sederhana("kamar delapan jumlah tiga") == {"no_kamar": "8", "jumlah": 3}
    assert parse_ubah_sederhana("merk aqua") == {"merk": "Aqua"}
    assert parse_ubah_sederhana("jadi 2 aqua") is None


@pytest.mark.parametrize("teks,ambigu", [
    ("sherlly 5, 3 kos pb le mineral", True),
    ("sudah dibayar sherlly 5, 3 kos pb le mineral", True),
    ("sherlly, 5, kos pb, le mineral, 2", False),
    ("sherlly sudah bayar dua aqua kamar 5 kos melati", False),
    ("budi kamar 3 kos mawar 2 le minerale 1 aqua", False),
])
def test_angka_ambigu(teks, ambigu):
    assert bool(angka_ambigu(teks)) is ambigu


@pytest.mark.parametrize("teks", ["ya", "Ya.", "iya", "ok", "oke", "sip", "nggih", "inggih", "ya simpan", "benar"])
def test_konfirmasi_ya(teks):
    assert kenali_perintah(teks).jenis == "konfirmasi"


@pytest.mark.parametrize("teks", ["ya sherlly kamar 5 kos pb 2 aqua", "yanto kamar 5 kos pb 2 aqua"])
def test_bukan_konfirmasi(teks):
    assert kenali_perintah(teks).jenis == "pesanan"



@pytest.mark.parametrize("teks", ["sudah semua", "sudah semuanya", "Sudah diantar semua", "semua sudah diantar"])
def test_sudah_semua(teks):
    assert kenali_perintah(teks).jenis == "sudah_semua"


def test_perintah_yang_diserahkan_ke_ai():
    assert kenali_perintah("sudah loro karo telu").jenis == "sudah_belum_jelas"
    cmd = kenali_perintah("ubah siji kamar wolu")
    assert cmd.jenis == "format_salah" and cmd.sisa
    cmd = kenali_perintah("ingatkan limo menit")
    assert cmd.jenis == "format_salah" and cmd.sisa
    assert kenali_perintah("ubah").sisa == "" and kenali_perintah("ingatkan").jenis == "interval_info"


@pytest.mark.parametrize("teks,sisa", [
    ("ubah kamar 8 jumlah 3", "kamar 8 jumlah 3"),
    ("Ubah merk aqua", "merk aqua"),
    ("ganti jumlah tiga", "jumlah tiga"),
])
def test_ubah_tanpa_nomor_untuk_data_ditahan(teks, sisa):
    cmd = kenali_perintah(teks)
    assert cmd.jenis == "ubah" and cmd.nomor == [] and cmd.sisa == sisa
