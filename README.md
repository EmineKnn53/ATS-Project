# ESE ATS – Aday Takip Sistemi

**ESE Software & Technology | Applicant Tracking System (ATS)**

Beykoz Üniversitesi Yazılım Mühendisliği – Yazılım Kalitesi dersi kapsamında geliştirilen web tabanlı aday takip sistemi.

![Python](https://img.shields.io/badge/Python-3.11.9-blue)
![Flask](https://img.shields.io/badge/Framework-Flask-black)
![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-336791)
![Tests](https://img.shields.io/badge/Tests-876%20passed-brightgreen)

## Projenin amacı

ESE ATS, iş ilanlarının yayınlanmasından aday başvurularının değerlendirilmesine ve mülakat sonuçlarının kaydedilmesine kadar işe alım süreçlerini merkezi bir sistem üzerinden yönetmeyi amaçlar. Aday ve insan kaynakları (İK) kullanıcılarına rollerine uygun arayüzler sunar.

## Proje ekibi

| Geliştirici |
| --- |
| Emine Kenan |
| Esra Gönenen |
| Sinem Çinar |

## Sistem özellikleri

### Aday modülü

- Hesap oluşturma, giriş ve çıkış.
- Tek kullanımlık kurtarma koduyla şifre sıfırlama; başarılı sıfırlama sonrasında yeni kurtarma kodu oluşturulması.
- Açık iş ilanlarını listeleme, pozisyon adına göre arama ve ilan detaylarını inceleme.
- PDF formatında, en fazla 5 MB boyutunda CV ile başvuru yapma; isteğe bağlı ön yazı ekleme.
- Başvuru durumunu, detaylarını ve mülakat bilgilerini görüntüleme.
- Başvuru alındı durumunda CV ve ön yazıyı güncelleme.
- Başvuru alındı veya inceleniyor durumunda başvuruyu geri çekme.
- Profil bilgilerini ve şifreyi güncelleme; e-posta adresinin korunması.

### İnsan kaynakları modülü

- Kontrol paneli, başvuru özetleri, yaklaşan mülakatlar ve İK ekip bilgileri.
- İş ilanı oluşturma, düzenleme, yayınlama, kapatma ve yeniden açma.
- Yayınlanmamış taslak ilanları silme.
- İlan değişiklikleri ve işlem geçmişini takip etme.
- Genel ve ilana özel başvuru listeleri, durum filtreleme ve tarih sıralama.
- Aday CV ve ön yazısını inceleme, başvuru durumunu yönetme.
- Mülakat planlama, yeniden planlama ve değerlendirme sonucu kaydetme.
- Şirket geneli ve ilana özel raporları görüntüleme ve CSV olarak indirme.

### Ortak özellikler

- Türkçe, masaüstü odaklı kullanıcı arayüzü.
- Açık ve koyu tema desteği.
- Ortak PostgreSQL veritabanı ve özel Supabase Storage alanı.
- Rol tabanlı erişim kontrolü ve sunucu tarafında iş kuralı doğrulaması.

## İş kuralları

- Bir aday aynı ilana yalnızca bir kez başvurabilir; geri çekilen başvuru yeniden oluşturulamaz.
- Adaylar yalnızca kendi profil ve başvuru verilerine erişebilir.
- Kapalı ilanlar yeni başvuru kabul etmez; mevcut başvurular korunur.
- Mülakat tarihi gelecekte olmalı ve aynı tarih/saatte başka bir mülakat bulunmamalıdır.
- Mülakat sonucu planlanan zaman gelmeden kaydedilemez; tamamlanan sonuç değiştirilemez.
- Başvuru durum değişiklikleri geçmiş kayıtlarında saklanır.

### Başvuru durum akışı

```mermaid
flowchart LR
    A[Başvuru Alındı] --> B[İnceleniyor]
    B --> C[Mülakat]
    B --> E[Reddedildi]
    C --> D[Kabul Edildi]
    C --> E
    A --> F[Geri Çekildi]
    B --> F
```

## Kullanılan teknolojiler

| Katman | Teknoloji |
| --- | --- |
| Programlama dili | Python 3.11.9 |
| Web uygulaması | Flask |
| Arayüz | HTML5, CSS3, JavaScript, Jinja2 |
| ORM | SQLAlchemy / Flask-SQLAlchemy |
| Form doğrulama | WTForms / Flask-WTF |
| Ortak veritabanı | PostgreSQL (Supabase) |
| Yerel geliştirme ve test | SQLite |
| CV depolama | Supabase Storage |
| Otomatik test | pytest |
| Sürüm kontrolü | Git ve GitHub |
| Proje yönetimi | GitHub Projects / Kanban |

## Yazılım mimarisi

Uygulama; sunum, uygulama yönlendirme, iş mantığı ve veri erişimi sorumluluklarını ayrı bileşenlerde ele alan katmanlı bir yapıya sahiptir.

```mermaid
flowchart TD
    U[Aday / İK] --> V[Jinja2 şablonları ve arayüz]
    V <--> R[Flask rotaları ve form doğrulama]
    R <--> S[Servis katmanı]
    S <--> M[SQLAlchemy modelleri]
    M <--> P[(PostgreSQL / SQLite)]
    S <--> C[Supabase Storage]
```

### Temel dosya ve klasör yapısı

```text
ATS-Project/
├── app.py                  # Flask uygulaması ve rotalar
├── extensions.py           # Ortak Flask uzantıları
├── forms.py                # Formlar ve doğrulama kuralları
├── models.py               # Veritabanı modelleri
├── services/               # İş mantığı ve veri işlemleri
├── templates/              # Jinja2 arayüz şablonları
│   ├── candidate/          # Aday ekranları
│   └── hr/                 # İK ekranları
├── static/                 # Statik arayüz kaynakları
├── tests/                  # Otomatik testler
├── requirements.txt        # Python bağımlılıkları
├── .gitignore
└── README.md
```

## Kurulum ve çalıştırma

### 1. Depoyu klonlayın

```powershell
git clone https://github.com/EmineKnn53/ATS-Project.git
cd ATS-Project
```

### 2. Sanal ortam oluşturun ve bağımlılıkları yükleyin

Windows PowerShell için:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 3. Ortam değişkenlerini yapılandırın

Proje kök dizininde `.env` dosyası oluşturun. Aşağıdaki değerler yalnızca örnektir; kendi yetkili bağlantı bilgilerinizi kullanın.

```dotenv
SECRET_KEY=REPLACE_WITH_RANDOM_SECRET
DATABASE_URL=REPLACE_WITH_POSTGRESQL_CONNECTION_URL
SUPABASE_URL=REPLACE_WITH_PROJECT_URL
SUPABASE_SECRET_KEY=REPLACE_WITH_SERVER_SIDE_KEY
SUPABASE_STORAGE_BUCKET=candidate-cvs
SESSION_COOKIE_SECURE=false
```

Rastgele Flask gizli anahtarı üretmek için `python -c "import secrets; print(secrets.token_hex(32))"` komutunu kullanabilirsiniz. Anahtarları GitHub'a yüklemeyin. HTTPS kullanılan dağıtım ortamlarında `SESSION_COOKIE_SECURE=true` olarak yapılandırılmalıdır.

PostgreSQL kullanılmadığında uygulama yerel SQLite veritabanına döner. CV işlemleri için yetkili Supabase bağlantısı ve özel `candidate-cvs` bucket'ı gereklidir. Bucket için PDF MIME türü ve 5 MB dosya sınırı yapılandırılmalıdır.

### 4. Veritabanını hazırlayın

Yeni ve boş bir geliştirme veritabanı için, bağlantı adresinin doğru olduğunu kontrol ettikten sonra tabloları oluşturun:

```powershell
python -c "from app import app; from extensions import db; ctx=app.app_context(); ctx.push(); db.create_all(); ctx.pop()"
```

Mevcut ortak veritabanı hazırsa bu adımı tekrarlamak gerekmez. `create_all()` mevcut tabloları silmez ve bir şema migrasyon aracı değildir. İK hesapları yetkili yönetici tarafından güvenli biçimde hazırlanmalıdır; aday kayıt ekranı İK hesabı oluşturmak için kullanılmaz. Proje ekibinin mevcut ortak ortamına erişim için ekipten yetki alınmalıdır.

### 5. Uygulamayı başlatın

```powershell
python app.py
```

Tarayıcıdan `http://127.0.0.1:5000` adresini açın. Bu komut yerel geliştirme içindir; Flask debug sunucusu üretim ortamında kullanılmamalıdır.

## Güvenlik ve veri koruma

- Şifreler ve kurtarma kodları açık metin yerine hash olarak saklanır.
- Kurtarma kodları tek kullanımlıdır; başarılı şifre sıfırlamasında yenilenir.
- Rol ve kayıt sahipliği kontrolleri sunucu tarafında gerçekleştirilir.
- Durum değiştiren işlemlerde CSRF koruması uygulanır.
- CV dosyalarında tür, boyut ve PDF imzası kontrolleri yapılır; dosyalar özel depolama alanında saklanır ve yetkili rotalar üzerinden sunulur.
- Hassas yapılandırma değerleri ortam değişkenlerinde tutulur; `.env` ve yerel veritabanı Git dışında bırakılır.
- Oturum çerezlerinde HttpOnly ve SameSite ayarları kullanılır; Secure ayarı HTTPS ortamı için yapılandırılabilir.

Bu önlemler kapsamlı bir sızma testi veya üretim güvenliği sertifikasyonu anlamına gelmez.

## Yazılım kalitesi ve testler

Geliştirme sürecinde PEP 8, modüler servis yapısı, açıklayıcı docstring kullanımı, tutarlı isimlendirme, Conventional Commits ve regresyon testleri esas alınmıştır.

Otomatik testler; veri modelleri, form doğrulama, kayıt ve giriş, şifre sıfırlama, yetkilendirme, ilan yönetimi, başvuru işlemleri, CV depolama, mülakat, raporlama, İK kontrol paneli ve aday profil yönetimini kapsar.

### Testleri çalıştırma

Gerçek ortak veritabanını kullanmadan, geçici SQLite ortamında testleri çalıştırmak için:

```powershell
$previousDatabaseUrl = $env:DATABASE_URL
$env:DATABASE_URL = "sqlite:///:memory:"
try {
    python -m pytest -q
} finally {
    if ($null -eq $previousDatabaseUrl) {
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:DATABASE_URL = $previousDatabaseUrl
    }
}
```

### Son doğrulanan regresyon sonucu

| Ölçüt | Sonuç |
| --- | ---: |
| Otomatik test sayısı | 876 |
| Başarılı test | 876 |
| Başarısız test | 0 |
| Test başarı oranı | %100 |

Sonuçlar 19 Aralık 2026 tarihli `4373cb1` uygulama sürümüne aittir. Test başarı oranı kod kapsama oranı değildir. SQLite testleri PostgreSQL'e özgü eşzamanlı işlem ve kilitleme davranışlarının tamamını doğrulamaz.

## Proje yönetimi ve dokümantasyon

Proje sekiz haftalık Kanban planı üzerinden yürütülmektedir. Planlanan uygulama geliştirme görevleri tamamlanmıştır. Yazılım test raporu (STR), sürüm notları ve kalite güvence sunumu teslim hazırlığı kapsamındadır.

- [GitHub deposu](https://github.com/EmineKnn53/ATS-Project)
- [GitHub Project Board](https://github.com/users/EmineKnn53/projects/1/views/1)

---

**ESE Software & Technology – ATS**  
Beykoz Üniversitesi | Yazılım Mühendisliği | Yazılım Kalitesi Dersi
