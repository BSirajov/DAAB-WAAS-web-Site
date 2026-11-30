<?php
/**
 * Issues a CSRF token and math CAPTCHA for a named public form.
 * Included from en/mail-csrf.php and az/mail-csrf.php.
 */
declare(strict_types=1);

require_once __DIR__ . '/mail-csrf-lib.php';
require_once __DIR__ . '/mail-send-once.php';

header('Content-Type: application/json; charset=UTF-8');
header('Cache-Control: no-store');

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET') {
    http_response_code(405);
    echo json_encode(['error' => 'method'], JSON_UNESCAPED_UNICODE);
    exit;
}

daab_mail_rate_limit('csrf-issue', 30, 600);

$form = daab_csrf_normalize_form((string) ($_GET['form'] ?? ''));
if ($form === '') {
    http_response_code(400);
    echo json_encode(['error' => 'form'], JSON_UNESCAPED_UNICODE);
    exit;
}

$issued = daab_csrf_issue($form);
echo json_encode([
    'ok' => true,
    'form' => $form,
    'csrf_token' => $issued['token'],
    'captcha_question' => $issued['question'],
    'expires' => $issued['expires'],
], JSON_UNESCAPED_UNICODE);
