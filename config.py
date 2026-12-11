import os

DB_PATH = os.environ.get("WIKI_DB", os.path.join(os.path.dirname(__file__), "data", "wiki_trend.db"))
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")

USER_AGENT = "BigDataUnsrat2026/1.0 (tugas kuliah; kontak: divalatada026@student.unsrat.ac.id)"

PAGEVIEWS_TOP_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
    "id.wikipedia/all-access/{y:04d}/{m:02d}/{d:02d}"
)
EVENTSTREAM_URL = "https://stream.wikimedia.org/v2/stream/recentchange"
EVENTSTREAM_WIKI = "idwiki"

WINDOW_HARI = 7
Z_AMBANG = 3.0
RASIO_AMBANG = 2.0
VIEWS_MINIMAL = 1000   

AWALAN_NON_KONTEN = (
    "halaman_utama", "istimewa:", "khusus:", "special:", "wikipedia:", "berkas:", "file:",
    "pengguna:", "templat:", "kategori:", "portal:", "bantuan:", "draf:", "-", "main_page",
)

KATEGORI_KATA_KUNCI = {
    "Olahraga": ["liga", "piala", "sepak bola", "sepak_bola", "bulu tangkis", "bulutangkis", "fc", "olimpiade",
                 "formula", "motogp", "nba", "tinju", "timnas", "tim nasional", "pssi", "uefa", "fifa", "turnamen"],
    "Hiburan": ["film", "serial", "drama", "album", "lagu", "penyanyi", "aktor", "aktris", "anime", "korea",
                "k-pop", "kpop", "musik", "konser", "episode", "(film", "(serial", "(lagu", "(album"],
    "Politik & Pemerintahan": ["presiden", "pemilu", "pilkada", "partai", "menteri", "dpr", "gubernur", "bupati",
                               "wali kota", "kabinet", "pemilihan umum", "pemerintah", "mahkamah"],
    "Bencana & Alam": ["gempa", "banjir", "tsunami", "gunung", "erupsi", "letusan", "badai", "kebakaran",
                       "longsor", "topan", "siklon"],
    "Sains & Kesehatan": ["covid", "virus", "penyakit", "vaksin", "kanker", "diabetes", "planet", "ilmu", "fisika",
                          "kimia", "biologi", "obat", "demam", "kesehatan"],
    "Agama & Budaya": ["islam", "kristen", "katolik", "hindu", "buddha", "nabi", "natal", "paskah", "ramadan",
                       "idul", "alkitab", "al-qur", "quran", "suku", "budaya", "adat"],
    "Sejarah & Tokoh": ["perang", "sejarah", "kerajaan", "kesultanan", "proklamasi", "kemerdekaan", "dinasti"],
    "Geografi & Tempat": ["kabupaten", "kota ", "provinsi", "pulau", "indonesia", "sungai", "danau", "negara"],
    "Teknologi": ["internet", "komputer", "perangkat lunak", "android", "iphone", "google", "facebook", "tiktok",
                  "youtube", "kecerdasan buatan", "openai", "chatgpt", "game", "windows"],
}
KATEGORI_DEFAULT = "Lainnya"
