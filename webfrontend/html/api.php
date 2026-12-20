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
if ($key === '') sw_deny(403, 'Noch nicht eingerichtet – bitte das Plugin „Solarweb Wetter“ öffnen und speichern.');
if (!isset($_GET['key']) || !is_string($_GET['key']) || !hash_equals($key, $_GET['key'])) sw_deny(403, 'Schlüssel falsch');

if (isset($_GET['page'])) {
    $html = @file_get_contents(LBPLOGDIR . '/wetter.html');
    header('Content-Type: text/html; charset=utf-8');
    header('Cache-Control: no-store');
    echo $html !== false ? $html : '<!DOCTYPE html><meta charset="utf-8"><p style="font:16px sans-serif">Noch keine Wetterdaten – bitte im Plugin „Jetzt abrufen“ drücken.</p>';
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
