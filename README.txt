3D Print Registry 0.1.4 (experimental)
Installation: backup HA including registry SQLite; finish the current print if possible.
Upload ZIP to /config, then run: cd /config && unzip -o print_registry_0.1.4.zip
Restart HA. Keep the existing integration and database.
Update existing dashboard resources to /local/print-registry-card.js?v=0.1.4 and /local/print-registry-cost-card.js?v=0.1.4.
Add JS module /local/print-registry-box-card.js?v=0.1.4.
New card: type: custom:print-registry-box-card ; printer: QIDI Q2
Map physical slots 1A-1D manually. Save with automatic sync OFF first.
Verify slot shown matches physical loaded slot. Only then enable auto sync.
Auto sync polls every 15 seconds, uses save_variables.enable_box and last_load_slot (or box_extras.last_load_slot), and POSTs spool_id to Moonraker only when a verified mapped slot differs. No printer firmware modifications. Unknown slot does not change active ID. Polling is not atomic with tool changes and may misattribute consumption. Do not rely on it for exact multi-color accounting. Disable it if slot reporting is wrong or when selecting an external spool. Mapping is stored in HA entry options, not in QIDI firmware/RFID data.
Registry correction button: replace entire job material with a single selected spool ID; 0 removes correction. Only use when entire job used one physical spool. Does not edit Spoolman stock counters. Costs recalculated from reported length and selected spool properties. Active color follows Moonraker independently from historical materials.
Energy and historical prices are estimates; unknown data remains unknown. No HA or printer end-to-end testing performed.

Version 0.1.4: cost card adds remaining time, ETA and live power. Optional YAML keys: remaining_time_entity, eta_entity, power_entity, print_state_entity. Defaults match QIDI Q2 installation. Frontend-only upgrade from 0.1.3: copy www/print-registry-cost-card.js and change its resource URL to ?v=0.1.4; no HA restart required. Full ZIP updates manifest version and requires HA restart.


0.1.6: Offline Moonraker serves persisted history and statistics, with retry backoff.
Spoolman inventory is refreshed independently and cached in SQLite. Current costs
are hidden while offline; unfinished jobs retain their last reported state.
Manual history correction requires Moonraker online. Includes graphical Box card 0.1.5.
Update all three Lovelace resource query strings to v=0.1.6.

0.1.7 EXPERIMENTAL: install only after current print ends. Backup full HA config and
registry SQLite first. Extract over /config, restart HA, change all three resource URLs
 to ?v=0.1.7. Existing database and entry retained. New allocations table is additive.
Active 3MF plan is read from Moonraker (max 32 MiB), using plate and saved tool-to-slot
mapping plus HA spool mapping. Plan is not actual consumption. Multi-color jobs with
only one reported spool no longer charge all length to it automatically. Recorder
remaining-weight sensor in grams is supported as fallback. Manual per-spool gram
correction for terminal jobs: Koryguj, enter 1:12.28, 4:130.48 (example only), or 0 to
remove correction. Does not adjust Spoolman stock. Legacy single-spool corrections
remain until replaced/cleared. Review old estimates; current mapping is not used to
infer historic plans. Box synchronization prefers loaded_slot and skips tool changes;
15-second polling remains non-atomic, so exact inventory attribution is not guaranteed.
No WebSocket event accounting or purge split in this release. HA runtime not tested.

0.1.8 EXPERIMENTAL — install over /config after backup; restart HA and update all
three Lovelace resource URLs to ?v=0.1.8. No existing records are deleted.
WebSocket listener subscribes to Box/print state changes and triggers a fresh
slot read and optional active-spool sync; 15-second polling remains fallback.
Slot changes are journaled in SQLite for diagnostics (14-day retention), not used
as exact purge accounting. No auto POST while standby or unknown slot. History
notifications invalidate Recorder and inventory caches, with polling fallback.
Inventory samples with an empty Moonraker pending_reports queue are stored in
SQLite (14 days). For completed multi-spool jobs, boundary samples within 75 s
before start and 120 s after end may reconstruct usage if the total agrees with
printer length within tolerance and no competing known print overlaps. This is
an estimate: shared spools, manual stock adjustments and asynchronous reporting
can still affect the result. A complete persisted job-specific 3MF plan can
allocate the reported length proportionally for completed jobs only, labelled
plan_estimate. Missing mapping or missing baseline leaves usage unknown. Manual
allocation wins; does not change Spoolman inventory. No exact purge separation.
For historical #00002F if no trustworthy per-spool history is recovered, optional
manual estimate: 1:11.32, 4:120.20 (4.66 PLN material). Do not apply to #00002E.
Tests cover pure Python accounting only; HA/Moonraker WebSocket runtime untested.

0.1.9 EXPERIMENTAL: includes the exact 0.1.8a history-card fix. Existing storage,
corrections, accounting and other cards are retained. Backup /config, extract ZIP
over /config, restart HA and update all three existing JS resource URLs to v=0.1.9.
Replace the old active filament card (not the cost card) with:
  type: custom:print-registry-filament-card
  printer: QIDI Q2
The new card is registered by print-registry-cost-card.js; no fourth resource.
Optional keys: active_spool_entity, print_state_entity. Defaults match this QIDI Q2.
During a print shows mapped 3MF spool plan plus reported consumption and active
spool; unknown values are not estimated by the card. If plan or mapping is missing,
shows available spools and a warning. Idle shows last active spool. Live remaining
weight comes from HA Spoolman sensors; absent sensors show unknown. UI refreshes
registry data every 5 s; backend coordinator still updates every 15 s plus events.
No guarantee of instantaneous active badge or exact purge accounting. No inventory
writes added. 54 Python tests and 6 simulated JS scenarios passed; no actual HA
runtime or browser visual test. Run node tests/test_filament_card.js for UI checks.

0.2.0 EXPERIMENTAL: backup /config and SQLite, finish printing, extract this ZIP
in /config and restart HA. Existing registry and resources remain intact.
Add JS module /local/print-registry-events-card.js?v=0.2.0. Create dashboard
view Log zdarzen (path log-zdarzen) and add examples/card.yaml as manual card.
Create automation using examples/notification.yaml; replace the two notify service
names and actual dashboard path. Push opens HA, where administrator can confirm
resume. No direct resume from push in this release. Polls print_stats and recent
history every 5 seconds; journals observed pauses, resumes, errors, cancellations
and changed messages for 90 days (card shows latest 500). Does not download raw
Klipper/Moonraker logs or distinguish manual/automatic pauses; short transitions
between polls can be missed. No cause inference. Resume checks current pause token,
job and state, but physical inspection is required; no atomic printer-side guard.
HA/firmware live testing not performed. Notification example alerts all pauses.

0.2.1 - diagnostyka pauz
- Nowe pauzy: natychmiastowy odczyt i ponowny odczyt po 15 s od wykrycia.
- HTTP Range: maksymalnie 512 KiB z konca kazdego logu na probe; brak Range dla duzych plikow jest raportowany, bez pobierania calego pliku.
- Analiza znacznikow czasu -60/+15 s, przy zalozeniu zgodnosci zegara i strefy drukarki z HA. Nie jest to ciagly odczyt przyrostowy. Przy duzym ruchu lub rotacji logu dane moga byc niedostepne.
- Komunikat firmware klasyfikowany regułami; wpis logu jest tylko podejrzeniem. Nie potwierdzamy pauzy recznej bez dowodu. Nieznane komunikaty pozostaja w materiale zrodlowym.
- Administrator moze wyswietlic szczegoly i ponowic analize historycznej pauzy (tylko dostepny fragment logu). Dane pozostaja w SQLite, bez kasowania historii wydrukow.
- Zasob Lovelace: /local/print-registry-events-card.js?v=0.2.1
- Powiadomienia: zaktualizuj automatyzacje wg examples/notification.yaml; ten sam tag aktualizuje powiadomienie pauzy.
- Wznowienie z karty pozostaje bez zmian; przed wznowieniem sprawdz drukarke. Nie dodano bezposredniego wznowienia z push.

0.2.2 - poprawki diagnostyki i korekta magazynu Spoolman
- Zainstaluj po zakonczeniu wydruku. Wykonaj kopie /config, SQLite i bazy Spoolmana.
- Rozpakuj ZIP nad istniejaca instalacja: cd /config && unzip -o print_registry_0.2.2.zip
- Zrestartuj Home Assistant. Zmien wersje zasobow Lovelace na ?v=0.2.2, szczegolnie
  /local/print-registry-card.js?v=0.2.2 oraz /local/print-registry-events-card.js?v=0.2.2.
- Ponow diagnostyke pauzy #000041: zapisany komunikat QDE_004_013 zostanie rozpoznany
  jako splatanie filamentu. Kody QDE z komunikatem producenta maja priorytet nad heurystyka.
  Rozne kody z tego samego preferowanego zrodla pozostaja jako kilka mozliwych przyczyn.
  Nieznany kod wyswietla oryginalny komunikat. Invalid stepper jako blad dodatkowy.
- Okno logow -60/+30 s, druga proba po 31 s od wykrycia pauzy. Stare logi pozostaja.
- Historia: Koryguj -> gramatura docelowa per szpula -> wybor aktualizacji Spoolmana.
  Przy pierwszej synchronizacji wpisz FAKTYCZNIE juz rozliczone gramy per szpula;
  0 tylko gdy nic nie odjeto. Nie zgaduj na podstawie planu slicera lub historii.
  Kolejna synchronizacja podpowiada ostatnia potwierdzona baze. Korekta magazynu
  zmienia used_weight o roznice, nie odejmuje calego wydruku ponownie. Zmiana szpuli
  oddaje zuzycie starej szpuli i obciaza nowa. Lokalna korekta nie zmienia magazynu.
  Usuniecie lokalnej korekty (0) nie cofa magazynu; w tym celu podaj jawna gramature
  docelowa. Brak automatycznej migracji lub ponownego rozliczenia starych wydrukow.
- Sync wymaga bezczynnej drukarki, polaczenia Moonrakera ze Spoolmanem i pustej kolejki
  pending_reports. Nie uruchamiaj drukowania i nie edytuj szpul w innych aplikacjach
  podczas korekty. API nie zapewnia transakcji obejmujacej kilka szpul ani CAS.
- SQLite: nowe tabele inventory_sync (ostatni stan) i inventory_sync_log (dziennik).
  Przed zapisem zapisany zostaje plan; po kazdym PATCH weryfikacja GET i zapis postepu.
  W razie niepotwierdzonego zapisu synchronizacja tego wydruku jest blokowana, aby
  nie naliczyc zuzycia dwukrotnie. Nie ponawiaj na slepo. Porownaj aktualne used_weight
  z planem i applied w dzienniku; ewentualnie wyrownaj magazyn recznie w Spoolmanie.
  W tej wersji nie ma automatycznego rollbacku ani interfejsu odblokowania pending.
- Testy lokalne: 68 testow Python, w tym 5 symulacji synchronizacji API i 4 nowe
  testy diagnostyki, 6 scenariuszy JS, kompilacja Python i skladnia JS poprawne.
  Brak testu end-to-end na rzeczywistym HA, QIDI i Spoolmanie.

0.2.3 - historyczna rediagnostyka i automatyzacje
- Rozpakuj ZIP nad poprzednia wersja i zrestartuj HA. Nie usuwaj SQLite.
- Zmien wersje zasobow JS na ?v=0.2.3. Dodaj zasob typu JavaScript module:
  /local/print-registry-automation-card.js?v=0.2.3
- Dodaj widok Automatyzacje i karte z examples/automation-card.yaml.
- Log: przycisk Przelicz nierozpoznane zdarzenia. Migracja przy starcie korzysta
  z zapisanych surowych logow i nie wysyla polecen do drukarki. Brak zapisanych
  logow wymaga indywidualnej ponownej diagnostyki.
- Whitelista startowa QDE_004_013, domyslnie wylaczona. Wymaga rzeczywistej
  encji binary_sensor potwierdzajacej ustapienie bledu (ON po pauzie), pustego
  print_stats.message, webhooks.ready i braku dodatkowych bledow diagnostycznych.
  Nie tworz sztucznego sygnalu potwierdzenia z timera. Firmware nie zostal
  zweryfikowany pod katem takiego sygnalu; do tego czasu uzywaj recznego wznowienia.
- Proba tylko dla nowej pauzy obserwowanej podczas druku; brak prob po restarcie
  dla juz aktywnej pauzy. Rezerwacja proby w SQLite przed POST, bez ponawiania
  niepewnego polecenia. Limit resetuje sie po potwierdzonym ciaglym drukowaniu.
- Zdarzenia auto_attempt, auto_sent, auto_blocked trafiaja do Log i HA event bus.
  Istniejaca automatyzacja powiadomien moze uwzglednic te rodzaje zdarzen.

0.2.4 - kontrolowana proba RESUME i blokada nawrotu
- Ustawienia po migracji 0.2.3 wymagaja ponownego wlaczenia automatyzacji.
- Brak obowiazkowej encji clear_sensor. Wlaczac tylko pod nadzorem.
- Okno nawrotu 15-3600 s (domyslnie 120 s), od zaobserwowanego stanu printing.
- Blokada w SQLite po nawrocie lub nieudanej probie. Dodatkowe bledy nadal blokuja RESUME.
- Odswiez zasoby JS do ?v=0.2.4.

0.2.5 - opcjonalny wyjatek komunikatu stepper
- Domyslnie wylaczony. Wymaga sprawdzenia QIDI Box i nadzoru.
- Tylko QDE_004_013 z dokladna sekwencja Exiting SD card print, wylaczenie ekstrudera, Invalid stepper box_stepper slot0-3, kod QIDI w ciagu 10 s.
- Pozostale blokady i limity zachowane. Log podaje konkretny powod odmowy.
- Odswiez zasoby JS do ?v=0.2.5.

0.2.6 - biezacy koszt materialu
- Przy braku uzgodnionego zuzycia pokazuje osobny szacunek z aktualnego licznika Moonraker i kompletnego planu 3MF.
- Dla jednego mapowanego filamentu pomija niepotwierdzone historyczne ID tylko w podgladzie; dla wielu stosuje proporcje dlugosci planu. Wartosci oznaczone ~.
- Nie zapisuje szacunku do Spoolmana ani jako rzeczywistego zuzycia w historii. Niepelny plan lub niezgodny aktywny filament pozostawia brak danych.
- Odswiez zasoby JS do ?v=0.2.6.

2.6.2 - rozroznienie 0 i braku danych, plan jednoszpulowy oraz filtr zmierzonych zer w widoku biezacym. Bez zmian magazynu. Zasoby JS ?v=2.6.2.

0.2.7 - powrot do numeracji 0.2.x; zawiera 2.6.2.
- Jedno POST resume, timeout 30 s, nastepnie weryfikacja tylko odczytem przez maks. 20 s.
- Log diagnostyki API: status HTTP, odpowiedz, typ i repr wyjatku, czas oraz obserwacje stanu.
- Brak potwierdzenia tego samego job ID i filename w stanie printing blokuje automatyczne wznowienia. Bez ponawiania POST.
- Zasoby JS ?v=0.2.7.
- Testuj pod nadzorem; nie potwierdza fizycznego usuniecia splatania.

0.2.8
- Resume request and verification timeouts configurable; default 60 + 60 seconds.
- Persistent guard deadline tracks configured timeouts. Late observed resume is logged separately; attribution is not assumed and safety block remains.
- Admin can grant box, history, inventory and manual resume rights per HA user in automation card. Configuration remains admin-only.
- History shows available journal statistics per job. Journal retention is 90 days; missing coverage and unattributed resumes are not invented. Block counts are not failed POST counts.
- Replace old notification automations using examples/notification.yaml and examples/summary-notification.yaml. No counter required. Notifications are best-effort; HA restart can interrupt delay, and filename comparison is not a unique job ID. No automatic creation of HA automations.
- Summary accounting depends on final coordinator refresh; missing fields remain null. No live HA or printer test performed.
