<?php
// JSON endpoint for the web frontend
require_once "common.php";
ini_set('display_errors', '0');

function out($d) {
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($d, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}
function fail($msg) { out(array('ok' => false, 'error' => $msg)); }

$isPost = $_SERVER['REQUEST_METHOD'] === 'POST';
if ($isPost) {
    if (strpos((string)(isset($_SERVER['CONTENT_TYPE']) ? $_SERVER['CONTENT_TYPE'] : ''), 'application/json') !== 0) fail('JSON erwartet');
    $in = json_decode((string)file_get_contents('php://input'), true);
    if (!is_array($in)) fail('Keine Daten');
    $action = isset($in['action']) ? (string)$in['action'] : '';
} else {
    $action = isset($_GET['action']) && $_GET['action'] === 'template' ? 'template' : '';
}

switch ($action) {
case 'state':
    out(sw_run('state'));

case 'live':
    out(sw_run('live', array(), null, 20));

case 'save':
    if (!isset($in['config']) || !is_array($in['config'])) fail('Keine Daten');
    out(sw_run('save', array(), json_encode($in['config'], JSON_UNESCAPED_UNICODE)));

case 'refresh':
    out(sw_run('refresh', array(), null, 90));

case 'update_tarife':
    out(sw_run('update-tarife', array(), null, 60));

case 'structure':
    out(sw_run('structure', empty($in['refresh']) ? array() : array('refresh' => 1), null, 60));

case 'voll':
    out(sw_run('voll', array('car' => isset($in['car']) ? (int)$in['car'] : 0, 'ein' => empty($in['ein']) ? 0 : 1), null, 90));

case 'hints':
    out(sw_run('hints', array(), null, 60));

case 'devices':
    $host = isset($in['host']) ? trim((string)$in['host']) : '';
    if ($host !== '' && !preg_match('/^\d{1,3}(\.\d{1,3}){3}$/', $host)) fail('Bitte eine Adresse wie 192.168.1.50 eingeben');
    out(sw_run('devices', empty($in['scan']) ? array() : array('scan' => 1, 'host' => $host), null, 100));

case 'outputs':
    $ms = isset($in['ms']) ? (string)$in['ms'] : '';
    $uuid = isset($in['uuid']) ? (string)$in['uuid'] : '';
    if (!preg_match('/^\d{1,3}$/', $ms) || !preg_match('/^[0-9a-f-]{30,40}$/', $uuid)) fail('Baustein ungültig');
    out(sw_run('outputs', array('ms' => $ms, 'uuid' => $uuid), null, 20));

case 'udp_check':
    $a = array('port' => isset($in['port']) ? (int)$in['port'] : 0);
    if (isset($in['ms']) && preg_match('/^[A-Za-z0-9][A-Za-z0-9.\-]{0,80}$/', (string)$in['ms'])) $a['ms'] = (string)$in['ms'];
    if (!empty($in['refresh'])) $a['refresh'] = 1;
    out(sw_run('udp-check', $a, null, 90));

case 'udp_all':
    out(sw_run('udp-all', array(), null, 30));

case 'log':
    $txt = (string)@file_get_contents(SW_LOG, false, null, max(0, (int)@filesize(SW_LOG) - 40000));
    out(array('ok' => true, 'log' => implode("\n", array_slice(explode("\n", rtrim($txt)), -200))));

case 'template':
    $kind = isset($_GET['kind']) ? (string)$_GET['kind'] : '';
    if (!in_array($kind, array('http', 'mqtt', 'udp'), true)) fail('Unbekannte Vorlage');
    $base = 'http://' . LBSystem::get_localip() . (lbwebserverport() != 80 ? ':' . lbwebserverport() : '') . '/plugins/' . basename(LBPHTMLDIR) . '/api.php';
    $r = sw_run('template', array('kind' => $kind, 'base' => $base));
    if (empty($r['ok'])) { header('Content-Type: text/plain; charset=utf-8'); echo $r['error']; exit; }
    header('Content-Type: application/xml; charset=utf-8');
    header('Content-Disposition: attachment; filename="' . $r['name'] . '"');
    echo $r['xml'];
    exit;
}
fail('Unbekannte Aktion');
