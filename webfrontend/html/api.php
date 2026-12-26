<?php
// HTTP interface for the Loxone Miniserver and the app weather page (no LoxBerry login, protected by a key).
//   api.php?key=<key>                one "name=value" per line (for a virtual HTTP input)
//   api.php?key=<key>&format=json    the same as JSON
//   api.php?key=<key>&page=1         the weather page for the Loxone app (weblink)
require_once "loxberry_system.php";
ini_set('display_errors', '0');

function sw_deny($code, $text) {
    http_response_code($code);
    header('Content-Type: text/plain; charset=utf-8');
    echo $text . "\n";
    exit;
}

$cfg = json_decode((string)@file_get_contents(LBPCONFIGDIR . '/solarweb.json'), true);
$key = is_array($cfg) && isset($cfg['key']) ? (string)$cfg['key'] : '';
if ($key === '') sw_deny(403, 'Noch nicht eingerichtet – bitte das Plugin „Strommanager“ öffnen und speichern.');
if (!isset($_GET['key']) || !is_string($_GET['key']) || !hash_equals($key, $_GET['key'])) sw_deny(403, 'Schlüssel falsch');

// Loxone sends its measured values here (Virtual Outputs), for example:
//   api.php?key=<key>&ingest=grid&value=-1.25    (Netzleistung in kW, + Bezug, - Lieferung)
//   api.php?key=<key>&ingest=pv&value=3.40       (PV-Leistung in kW; weitere: soc, limit, ww, wwpower, wp1, wp2, heizvl, heizrl, raum, ziel1, ziel2, autos, waschen)
//   api.php?key=<key>&ingest=presence&value=1
//   api.php?key=<key>&ingest=load&value=2.34     (gesamte Hauslast in kW)
//   api.php?key=<key>&ingest=persons&value=2     (Anzahl Personen, optional)
//   api.php?key=<key>&ingest=soc1&value=71       (Ladestand Auto 1 in %; soc2 = Auto 2)
//   api.php?key=<key>&ingest=voll1&value=1       (Taste „Morgen voll“ für Auto 1, 0 = wieder aus; voll2 = Auto 2)
//   api.php?key=<key>&ingest=home1&value=1       (Auto 1 zuhause; home2 = Auto 2)
if (isset($_GET['ingest'])) {
    $metric = (string)$_GET['ingest'];
    if ($metric === 'voll1' || $metric === 'voll2') {        // computes the plan again in the background
        shell_exec('PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 LBHOMEDIR=' . escapeshellarg(LBHOMEDIR) . ' timeout 120 python3 ' . escapeshellarg(LBPBINDIR . '/solarweb.py')
            . ' voll --car=' . substr($metric, 4) . ' --ein=' . (isset($_GET['value']) && (float)$_GET['value'] > 0 ? 1 : 0) . ' > /dev/null 2>&1 &');
        header('Content-Type: text/plain; charset=utf-8');
        echo "ok\n";
        exit;
    }
    if (!in_array($metric, array('grid', 'limit', 'load', 'pv', 'soc', 'ww', 'wwpower', 'wp1', 'wp2', 'heizvl', 'heizrl', 'raum', 'soc1', 'soc2', 'ziel1', 'ziel2', 'home1', 'home2', 'autos', 'waschen', 'presence', 'persons'), true)) sw_deny(400, 'Unbekannte Groesse');
    $raw = isset($_GET['value']) ? str_replace(',', '.', (string)$_GET['value']) : '';
    if (!is_numeric($raw)) sw_deny(400, 'Zahl erwartet');
    $file = LBPLOGDIR . '/consumption_in.json';
    $fp = @fopen($file, 'c+');
    if ($fp === false) sw_deny(500, 'Speichern nicht moeglich');
    flock($fp, LOCK_EX);
    $cur = json_decode((string)stream_get_contents($fp), true);
    if (!is_array($cur)) $cur = array();
    $cur[$metric] = array('v' => (float)$raw, 'ts' => time());
    rewind($fp);
    ftruncate($fp, 0);
    fwrite($fp, json_encode($cur));
    fflush($fp);
    flock($fp, LOCK_UN);
    fclose($fp);
    // power values are also kept one by one: the plugin adds them up to kWh and quarter-hour peaks every 5 minutes
    if (in_array($metric, array('grid', 'pv', 'load', 'wwpower', 'wp1', 'wp2', 'autos', 'waschen'), true)) {
        $samples = LBPLOGDIR . '/samples.txt';
        clearstatcache();
        if ((int)@filesize($samples) < 2000000) {      // cron not running: do not fill the RAM disk
            @file_put_contents($samples, time() . ' ' . $metric . ' ' . (float)$raw . "\n", FILE_APPEND | LOCK_EX);
        }
    }
    header('Content-Type: text/plain; charset=utf-8');
    echo "ok\n";
    exit;
}

// energy flow and tiles for the open app page; all viewers share one answer for some seconds
if (isset($_GET['live'])) {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    $file = LBPLOGDIR . '/live_app.json';
    clearstatcache();
    $txt = time() - (int)@filemtime($file) < 8 ? (string)@file_get_contents($file) : '';
    if ($txt === '') {
        $txt = (string)shell_exec('PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 LBHOMEDIR=' . escapeshellarg(LBHOMEDIR) . ' timeout 20 python3 ' . escapeshellarg(LBPBINDIR . '/solarweb.py') . ' live 2>/dev/null');
        $d = json_decode($txt, true);
        if (!is_array($d)) $txt = '{"ok":false}';
        elseif (!empty($d['ok'])) @file_put_contents($file, $txt, LOCK_EX);
    }
    echo $txt;
    exit;
}

if (isset($_GET['page'])) {
    $html = @file_get_contents(LBPLOGDIR . '/wetter.html');
    header('Content-Type: text/html; charset=utf-8');
    header('Cache-Control: no-store');
    echo $html !== false ? $html : '<!DOCTYPE html><meta charset="utf-8"><p style="font:16px sans-serif">Noch keine Daten – bitte im Plugin „Jetzt aktualisieren“ drücken.</p>';
    exit;
}

$st = json_decode((string)@file_get_contents(LBPLOGDIR . '/values.json'), true);
$vals = is_array($st) && isset($st['values']) && is_array($st['values']) ? $st['values'] : array();
header('Cache-Control: no-store');
if (isset($_GET['format']) && $_GET['format'] === 'json') {
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(array('ok' => true, 'ts' => isset($st['ts']) ? $st['ts'] : 0, 'values' => $vals));
    exit;
}
header('Content-Type: text/plain; charset=utf-8');
$lines = array();
foreach ($vals as $k => $v) {
    if (is_bool($v)) $v = $v ? 1 : 0;
    $lines[] = $k . '=' . $v;
}
echo implode("\n", $lines) . "\n";
