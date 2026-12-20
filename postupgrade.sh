#!/bin/bash
# Restore config + data after an upgrade
PFOLDER=$3
LBHOME=${5:-$LBHOMEDIR}
SAVE="$LBHOME/data/plugins/.${PFOLDER}_upgrade"
mkdir -p "$LBHOME/data/plugins/$PFOLDER"
if [ -d "$SAVE" ]; then
    echo "<INFO> Stelle Konfiguration wieder her"
    cp -a "$SAVE/config/." "$LBHOME/config/plugins/$PFOLDER/" 2>/dev/null
    cp -a "$SAVE/data/." "$LBHOME/data/plugins/$PFOLDER/" 2>/dev/null
    rm -rf "$SAVE"
    echo "<OK> Wiederhergestellt"
fi
chmod 700 "$LBHOME/data/plugins/$PFOLDER" 2>/dev/null
chmod 600 "$LBHOME/config/plugins/$PFOLDER/solarweb.json" 2>/dev/null
exit 0
