# Fejlesztői dokumentáció

Ez az útmutató a játékvezető-kiosztó alkalmazás felépítését, helyi indítását, adatkezelését és PythonAnywhere-en való telepítését írja le.

## A projekt áttekintése

Az alkalmazás Flask backenddel és natív JavaScript/CSS frontenddel működik. Az adatokat SQLite tárolja. A beérkező Excel-fájlból a backend meccseket olvas be, az admin vagy a feltöltő küldő kiosztást kérhet, majd a piszkozat véglegesíthető. A játékvezetők csak a végleges kiosztást látják.

```text
frontend/                     Statikus HTML, CSS és JavaScript
  index.html                  Az egyoldalas alkalmazás HTML váza
  styles.css                  Közös felületstílusok
  js/app.js                   Indítás, belépési állapot és nézetváltás
  js/api.js                   Fetch wrapper, CSRF és API-hibák
  js/login.js                 Belépőképernyő
  js/admin.js                 Adminisztrációs nézet
  js/sender.js                Küldői meccs- és kiosztáskezelés
  js/referee.js               Játékvezetői profil és meccsek
  js/common.js                Közös felületi komponensek
backend/
  app.py                      Flask alkalmazás és HTTP-végpontok
  auth.py                     Munkamenet- és szerepkör-ellenőrzés
  services/
    database.py               SQLite-séma, inicializálás és kapcsolatok
    auth_service.py           Felhasználók és jelszavak
    referee_service.py        Játékvezetői profilok
    ref_pool_service.py       Aktív kiosztási játékvezetői kör
    excel_import.py           Excel beolvasás és ellenőrzés
    excel_export.py           Kiosztás visszaírása az eredeti Excelbe
    match_pool_service.py     Feltöltések, kiosztások és értesítések tárolása
    assigner_service.py       Kiosztási algoritmus
  data/
    distances.json            A futó alkalmazás által használt távolságmátrix
    assignment.sqlite3        Alapértelmezett helyi adatbázis; nincs Gitben
  utils/
    build_road_graph.py       Úthálózati gráf letöltése
    get_road_distances.py     Távolságmátrix előállítása gráfból
  tests/                      Backend API-tesztek
requirements.txt              Rögzített Python-csomagverziók
```

## Fő működési folyamat

1. A küldő `.xlsx` fájlt tölt fel a `POST /matches` végpontra.
2. Az Excel-importáló ellenőrzi a táblázat oszlopait és sorait, majd eltárolja a normalizált meccseket és az eredeti fájl bájtjait.
3. A kiosztási kör (`ref_pool`) aktív játékvezetőiből és az adott napra elérhető játékvezetőkből a kiosztó jelölt stábokat állít elő.
4. A rendszer az összetartozó páros meccseket egy kiosztási egységként kezeli. A keresés a kevés jelölttel rendelkező egységekkel kezd, és először teljes, szabályos megoldást keres. Ha nincs teljes megoldás, részleges piszkozatot készíthet.
5. A kiszámolt piszkozat az adatbázisban tárolódik. A küldő véglegesíti; csak ezután jelennek meg a mérkőzések a játékvezetői oldalakon.
6. Excel-exportnál az eredeti feltöltött fájl munkafüzetébe kerülnek vissza a játékvezetők.

### A kiosztás keresési sorrendje

A jelölt stábokat a program útvonalhossz szerint rendezi, az azonos hosszú jelöltek sorrendjét véletlenszerűsíti, majd mélységi visszalépéses kereséssel keresi az első teljes kiosztást. Ez a sorrend a rövidebb utaknak kedvez, de a keresés **nem bizonyítja, hogy a megtalált teljes kiosztás globálisan a legrövidebb össztávú**.

A `POST /uploads/<id>/assign` jelenleg szinkron módon, a HTTP-kérésben futtatja a teljes keresést. Nagy vagy nehezen kiosztható meccslistánál ez hosszú lehet. PythonAnywhere-en a hozzá tartozó 2026. november 6-i access logban volt 300 másodperces 504, valamint későbbi 502; a `POST /matches` feltöltések eközben gyors, 201-es választ adtak. Nagyobb készletnél a keresés futási idejét és memóriaigényét kell csökkenteni, illetve a hosszú feladatot külön háttérfolyamatban futtatni.

## Excel-fájl formátuma

A beolvasó a munkalap **8. sorát** tekinti fejlécnek. Ezek az oszlopnevek kötelezők:

- `Versenytípus`
- `Megye Név`
- `Dátum`
- `Időpont`
- `Mérkőzés státusza`
- `Verseny név`
- `Hazai csapat`
- `Vendég csapat`
- `Cím`
- `Korosztály`

A törölt meccsek és az U-6–U-11 korosztályú sorok kimaradnak. A Hajdú-Bihar megyei meccseket a rendszer akkor is elfogadja, ha a cím nem szerepel a távolságmátrixban; ilyenkor Debrecent használ alapértelmezett helyszínként, és figyelmeztetést ad. Más megyéből csak a távolságmátrixban szereplő településű meccsek kerülnek be. Üres cím esetén szintén Debrecen az alapérték.

A verseny neve határozza meg a szükséges játékvezetői létszámot; az ismeretlen versenynevek három főt igényelnek. A versenytípusból származik a szükséges keretkategória. A távolságmátrix új településsel való bővítésekor az `excel_import.py` településfeloldását is ellenőrizni kell.

## Helyi fejlesztői környezet

Python 3.13 használata javasolt. macOS/Linux példa:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Az alkalmazás az `auth` és `services` modulokat felső szintű importként használja, ezért a Flask fejlesztői szervert a `backend` könyvtárból indítsd:

```bash
cd backend
python -m flask --app app run --debug
```

A szerver alapértelmezés szerint a `http://127.0.0.1:5000` címen indul. A helyi adatbázis automatikusan létrejön a `backend/data/assignment.sqlite3` útvonalon.

### Környezeti változók

| Változó | Cél | Alapértelmezés / megjegyzés |
|---|---|---|
| `REFEREE_DATABASE_PATH` | SQLite-adatbázis teljes elérési útja | `backend/data/assignment.sqlite3` |
| `FLASK_SECRET_KEY` | Flask session-cookie aláírókulcsa | Ha nincs megadva, indulásonként új véletlen kulcs keletkezik; tartós környezetben stabil értéket kell beállítani. |
| `FLASK_COOKIE_SECURE` | Csak HTTPS-en küldött session-cookie | `true` értékkel éles HTTPS-deployban. HTTP-s helyi fejlesztésben maradjon kikapcsolva. |

Ne tedd a titkos kulcsot Gitbe. A `FLASK_SECRET_KEY` változtatása minden meglévő munkamenetet érvénytelenít. A CSRF-token a Flask sessionhöz kötött; minden módosító API-kérés küldje az `X-CSRF-Token` fejlécet.

### Friss adatbázis és induló fiókok

Az első adatbázis-kapcsolat létrehozza a táblákat és kompatibilis kiegészítő mezőket. Ha az adatbázisban még egyetlen felhasználó sincs, a rendszer létrehozza az `admin` és `kuldo` fiókot. Kezdeti jelszavuk megegyezik a felhasználónévvel, és az első belépéskor meg kell változtatni. Valós adatokkal vagy éles rendszeren ne hagyd meg ezeket az induló jelszavakat.

A rendszer nem tölt be kezdeti adatokat régi JSON-fájlokból. Az adatbázis és a `distances.json` két külön adatforrás; új adatbázis nem épül fel JSON-állományokból.

## Adatmodell és tranzakciók

- `referees`: a játékvezetői profil JSON-szövegként, azonosító alapján.
- `users`: bejelentkezési fiók, jelszóhash, szerepkör, aktivitás és opcionális játékvezető-kapcsolat.
- `ref_pool`: a kiosztásban figyelembe vett játékvezetők azonosítói.
- `uploads`, `upload_dates`, `matches`: forrásfájl, feltöltési metaadatok és normalizált alapmeccsek.
- `assignment_versions`, `version_matches`: piszkozatok, véglegesített kiosztások és korábbi verziók.
- `assignment_unused_referees`: adott kiosztásnál fel nem használt játékvezetők.
- `upload_referee_exclusions`: egy feltöltés adott napjára küldő által letiltott játékvezetők.
- `notifications`: például új játékvezetői lemondás miatt szükséges újrakiosztás értesítései.

A `connect()` kontextuskezelő normál kilépéskor commitol, kivételnél rollbacket végez, végül lezárja a kapcsolatot. A kapcsolatok bekapcsolják az idegen kulcsokat és a 30 másodperces busy timeoutot. Az inicializálás WAL naplózási módra állítja az SQLite-ot. A `referees.profile_json` és a meccs JSON-mezői alkalmazásszintű adatstruktúrák; ezek kulcsainak átnevezésekor a kapcsolódó szolgáltatásokat is módosítani kell.

Az SQLite-adatbázis nem része a Git-repónak. Deploy során a tartós adatbázist a kódtól külön helyen tárold; a kód frissítése ne hozzon létre új, üres éles adatbázist. Élő WAL-adatbázis mentésére használd az SQLite Backup API-t, vagy állítsd le az alkalmazást a fájlmásolás előtt.

## API áttekintés

Minden módosító (`POST`, `PUT`, `PATCH`, `DELETE`) kéréshez session-cookie és érvényes `X-CSRF-Token` fejléc kell. A token a `GET /auth/csrf` végponttal kérhető le.

| Végpont | Jogosultság | Funkció |
|---|---|---|
| `GET /auth/csrf` | nyilvános | CSRF-token létrehozása vagy lekérése |
| `POST /auth/login`, `POST /auth/logout` | nyilvános / bejelentkezett | Belépés és kilépés |
| `GET /auth/me`, `POST /auth/change-password` | bejelentkezett | Munkamenet és jelszócsere |
| `GET /users`, `POST /users`, `PUT /users/<id>/active`, `POST /users/<id>/reset-password` | admin | Fiókok kezelése |
| `GET /referees` | admin, küldő | Játékvezetői lista |
| `POST /referees`, `PUT /referees/<id>`, `DELETE /referees/<id>` | admin | Játékvezetői profilok adminisztrációja |
| `GET /ref-pool`, `POST /ref-pool` | admin, küldő | Kiosztási kör megtekintése és cseréje |
| `GET /me/referee`, `PUT /me/referee`, `GET /me/matches` | játékvezető | Saját profil, elérhetőség és végleges meccsek |
| `GET /notifications`, `POST /notifications/<id>/read` | admin, küldő | Értesítések megtekintése/olvasottnak jelölése |
| `POST /matches` | admin, küldő | Excel-feltöltés és meccsimport |
| `GET /uploads`, `GET /uploads/<id>` | admin, küldő | Feltöltések és meccseik megtekintése |
| `GET /uploads/<id>/export` | admin vagy a feltöltés tulajdonosa | Kiosztás exportálása az eredeti Excelbe |
| `GET/PUT /uploads/<id>/referee-exclusions` | admin vagy a feltöltés tulajdonosa | Napi játékvezető-kizárások kezelése |
| `POST /uploads/<id>/assign` | admin vagy a feltöltés tulajdonosa | Kiosztási piszkozat létrehozása |
| `POST /uploads/<id>/finalize`, `DELETE /uploads/<id>` | admin vagy a feltöltés tulajdonosa | Piszkozat publikálása vagy feltöltés törlése |
| `GET /matches?date=YYYY-MM-DD` | admin, küldő | Meccsek lekérése; küldőnél saját feltöltésekből |

A küldők más küldők feltöltéseit és azok meccseit megtekinthetik, de a módosító műveleteket a saját feltöltéseikre korlátozza a backend. Az admin jogosultsága minden feltöltésre kiterjed. A jogosultságokat mindig backend oldalon kell ellenőrizni; a frontend gombjainak elrejtése nem jogosultságvédelem.

## PythonAnywhere deploy

1. Klónozd a használandó ágat a saját home mappádba.
2. A webapp konfigurációjában állítsd be a projekt gyökerét, válaszd a projekt Python-verzióját, és add meg a hozzá létrehozott virtuális környezetet.
3. A WSGI fájlban add hozzá a `backend` mappát az importútvonalhoz. Az adatbázis útvonalát és a stabil `FLASK_SECRET_KEY` értéket az app importja előtt állítsd be, majd exportáld az alkalmazást `application` néven:

   ```python
   import os
   import sys

   home = "/home/<pythonanywhere-felhasználó>"
   project_dir = os.path.join(home, "referee_assignment_optimizer")
   backend_dir = os.path.join(project_dir, "backend")
   data_dir = os.path.join(home, "referee_data")
   os.makedirs(data_dir, exist_ok=True)
   sys.path.insert(0, backend_dir)

   os.environ["REFEREE_DATABASE_PATH"] = os.path.join(data_dir, "assignment.sqlite3")
   os.environ["FLASK_COOKIE_SECURE"] = "true"
   os.environ["FLASK_SECRET_KEY"] = "<titkos, stabil kulcs>"

   from app import app as application
   ```

   A titkos kulcs legyen hosszú, véletlenszerű, ne kerüljön Gitbe, és worker-újraindítások között maradjon változatlan. Éles oldalt HTTPS-en használj.
4. Az alkalmazás webes indításához a WSGI `application` változót használja; ne indíts külön Flask fejlesztői szervert, és ne hívd meg szerverüzemben az `app.run()`-t.
5. A free csomag tárhelykerete miatt a teljes `requirements.txt` PythonAnywhere-en túl nagy lehet. A webalkalmazás futásidejében közvetlenül használt külső csomagok: Flask, pandas és openpyxl. A `requirements.txt` ezen felül az offline úthálózat-építő segédprogramok geospaciális csomagjait is tartalmazza.
6. Kódfrissítés után ellenőrizd, hogy az adatbázis a home mappában maradt, majd reloadold a webappot. Hibánál vizsgáld meg az Error, Server és Access logot együtt.

### PythonAnywhere hibakeresés

- **CSRF-hiba mobilon:** használd a HTTPS-es domaint; a session-cookie-nak ugyanazzal az origin-nel kell visszaérkeznie. A `FLASK_SECRET_KEY` ne változzon reloadkor.
- **502/504 kiosztáskereséskor:** az Access log `POST /uploads/<id>/assign` bejegyzése mutatja a választ és futási időt. Az 300 másodperc körüli 504 a kérésidőkorlátot jelzi. A Server logban a worker kényszerű leállítása is látható lehet.
- **Sikertelen Excel-import:** a `POST /matches` státusza és válaszideje alapján különíthető el az importhibától a későbbi kiosztási hibától. 201-es válasz esetén a feltöltés elmentődött.
- Ne indítsd el ugyanazt a lassú kiosztást sokszor egymás után; free webappnál egyetlen worker szolgálja ki a kéréseket.

## Távolságadatok és segédprogramok

A futó alkalmazás az `backend/data/distances.json` fájlt importáláskor betölti; hiánya megakadályozza az Excel-import és a kiosztó modul betöltését. Az `road_network.graphml` csak a gráfalapú távolságmátrix újraépítéséhez szükséges. A két `backend/utils` program adatletöltést és útvonal-számítást végez; ezek nem részei a webes kérésfolyamatnak, és éles webworkerben ne futtasd őket.

## Tesztek és ellenőrzés

A meglévő backend API-tesztek futtatása:

```bash
cd backend
python -m unittest discover -s tests
```

A frontend JavaScript szintaktikai ellenőrzése Node.js-szel:

```bash
node --check frontend/js/app.js
```

További frontend modulok ellenőrzéséhez futtasd ugyanezt a `frontend/js/` fájlokon. Az adatbázist érintő új viselkedéshez izolált tesztadatbázist használj; az éles SQLite-fájlon ne futtass teszteket.
