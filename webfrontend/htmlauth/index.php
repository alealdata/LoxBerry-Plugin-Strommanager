<?php
require_once "loxberry_web.php";
require_once "common.php";
ini_set('display_errors', '0');

$tabs = array('overview' => 'Übersicht', 'settings' => 'Einstellungen', 'loxone' => 'Loxone & App', 'log' => 'Protokoll');
$tab = isset($_GET['tab']) && is_string($_GET['tab']) && isset($tabs[$_GET['tab']]) ? $_GET['tab'] : 'overview';
$navbar = array();
$i = 1;
foreach ($tabs as $k => $label) {
    $navbar[$i] = array('Name' => $label, 'URL' => 'index.php?tab=' . $k);
    if ($k == $tab) $navbar[$i]['active'] = true;
    $i++;
}
LBWeb::lbheader("Solarweb Wetter", "", "help.html");
$apiBase = 'http://' . LBSystem::get_localip() . (lbwebserverport() != 80 ? ':' . lbwebserverport() : '') . '/plugins/' . basename(LBPHTMLDIR) . '/api.php';
$js = JSON_HEX_TAG | JSON_HEX_AMP;
?>
<link rel="stylesheet" href="ui.css?v=<?= h(@filemtime(__DIR__ . '/ui.css')) ?>">
<div id="sw-app" data-role="none" data-enhance="false"><div id="sw-root">Lade …</div></div>
<div id="sw-toast" role="status"></div>
<script>
const TAB = <?= json_encode($tab, $js) ?>;
const API_BASE = <?= json_encode($apiBase, $js) ?>;
</script>
<script src="ui.js?v=<?= h(@filemtime(__DIR__ . '/ui.js')) ?>"></script>
<?php
LBWeb::lbfooter();
