<?php
// Shared helpers for the Solarweb web frontend
require_once "loxberry_system.php";

define('SW_PY', LBPBINDIR . '/solarweb.py');
define('SW_LOG', LBPLOGDIR . '/solarweb.log');

// Run the plugin's Python command. Settings (with the password) are handed over on stdin, never as an
// argument, so the password never shows up in the process list.
function sw_run($action, $args = array(), $stdin = null, $timeout = 60) {
    setlocale(LC_CTYPE, 'C.UTF-8', 'de_DE.UTF-8', 'en_US.UTF-8');   // otherwise escapeshellarg() drops umlauts
    $cmd = 'PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 LBHOMEDIR=' . escapeshellarg(LBHOMEDIR) . ' timeout ' . (int)$timeout
         . ' python3 ' . escapeshellarg(SW_PY) . ' ' . escapeshellarg($action);
    foreach ($args as $k => $v) $cmd .= ' ' . escapeshellarg('--' . $k . '=' . (string)$v);
    $desc = array(0 => array('pipe', 'r'), 1 => array('pipe', 'w'), 2 => array('pipe', 'w'));
    $p = @proc_open($cmd, $desc, $pipes);
    if (!is_resource($p)) return array('ok' => false, 'error' => 'Konnte das Plugin nicht starten');
    if ($stdin !== null) fwrite($pipes[0], $stdin);
    fclose($pipes[0]);
    $out = stream_get_contents($pipes[1]);
    fclose($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[2]);
    proc_close($p);
    $lines = array_values(array_filter(explode("\n", trim($out))));
    $res = json_decode(count($lines) ? end($lines) : '', true);
    return is_array($res) ? $res : array('ok' => false, 'error' => 'Ungültige Antwort: ' . substr($out . $err, 0, 400));
}

function sw_json($path, $default = array()) {
    $d = json_decode((string)@file_get_contents($path), true);
    return is_array($d) ? $d : $default;
}

function h($s) {
    return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8');
}
