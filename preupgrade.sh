#!/bin/bash
# Backup config + data (key, history) before the old version is removed
PFOLDER=$3
LBHOME=${5:-$LBHOMEDIR}
SAVE="$LBHOME/data/plugins/.${PFOLDER}_upgrade"
echo "<INFO> Sichere Konfiguration"
rm -rf "$SAVE"
mkdir -p "$SAVE/config" "$SAVE/data"
cp -a "$LBHOME/config/plugins/$PFOLDER/." "$SAVE/config/" 2>/dev/null
cp -a "$LBHOME/data/plugins/$PFOLDER/." "$SAVE/data/" 2>/dev/null
# the tariff table belongs to the plugin: the new version brings its own
rm -f "$SAVE/config/netztarife.json"
echo "<OK> Sicherung abgeschlossen"
exit 0
