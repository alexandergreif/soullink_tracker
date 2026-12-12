-- Nur für isolierte Diagnosen. Für einen Run erzeugt start_spieler.bat
-- die vollständige Konfiguration unter SoulLink.lua im Spielerordner.
-- Dort landen weder Token noch Zugangscode. Bitte kein Profil umbenennen,
-- um ein anderes Gerät oder einen anderen Spieler zu imitieren.
--
-- Optional für Offline-Tests ohne Übertragung: Als config.lua neben dem
-- Beobachter speichern. Zielordner vorher separat anlegen. Diese Mini-Karte
-- deckt nur die drei Orte der Testsequenz ab.
return {
    out_dir = "C:/SoulLink-Diagnose/isoliert",
    run_id = "offline-test",
    player_id = "test-person",
    game = "SoulSilver",
    places = {
        [33] = "r29",
        [34] = "r30",
        [67] = "cherry",
    },
}
