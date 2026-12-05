import pytest

from app.angka import ambil_daftar_angka, kata_ke_angka, normalisasi_angka_str, normalisasi_jumlah


@pytest.mark.parametrize("teks,hasil", [
    ("1", 1), ("satu", 1), ("dua", 2), ("tiga", 3), ("lima", 5), ("tujuh", 7),
    ("sepuluh", 10), ("sebelas", 11), ("dua belas", 12), ("dua puluh", 20),
    ("dua puluh tiga", 23), ("seratus", 100), ("seratus dua belas", 112),
    ("TUJUH", 7), ("aqua", None), ("", None),
])
def test_kata_ke_angka(teks, hasil):
    assert kata_ke_angka(teks) == hasil


@pytest.mark.parametrize("teks,hasil", [
    ("7", [7]), ("7, 8", [7, 8]), ("7 8", [7, 8]), ("tujuh dan delapan", [7, 8]),
    ("dua belas, tiga belas", [12, 13]), ("#7 & #8", [7, 8]), ("sepuluh dua", [10, 2]),
    ("dibayar sherlly 5", None), ("5 aqua", None),
])
def test_daftar_angka(teks, hasil):
    assert ambil_daftar_angka(teks) == hasil


def test_normalisasi():
    assert normalisasi_angka_str("lima") == "5"
    assert normalisasi_angka_str("kamar dua belas") == "12"
    assert normalisasi_angka_str("5A") == "5A"
    assert normalisasi_jumlah("tiga") == 3
    assert normalisasi_jumlah(0) is None
    assert normalisasi_jumlah("2 galon") == 2
