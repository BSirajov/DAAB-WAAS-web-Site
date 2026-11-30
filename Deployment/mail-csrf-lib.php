<?php
/**
 * Session CSRF tokens and a simple math CAPTCHA for public mail forms.
 */
declare(strict_types=1);

function daab_csrf_boot(): void
{
    if (session_status() === PHP_SESSION_ACTIVE) {
        return;
    }
    $secure = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
        || ((string) ($_SERVER['SERVER_PORT'] ?? '') === '443');
    session_set_cookie_params([
        'lifetime' => 0,
        'path' => '/',
        'secure' => $secure,
        'httponly' => true,
        'samesite' => 'Lax',
    ]);
    session_name('DAABSESSID');
    session_start();
}

/**
 * @return array{token:string,question:string,expires:int}
 */
function daab_csrf_issue(string $form): array
{
    daab_csrf_boot();
    $form = daab_csrf_normalize_form($form);
    $a = random_int(1, 9);
    $b = random_int(1, 9);
    $token = bin2hex(random_bytes(32));
    $answer = (string) ($a + $b);
    $expires = time() + 1800;
    if (!isset($_SESSION['daab_forms']) || !is_array($_SESSION['daab_forms'])) {
        $_SESSION['daab_forms'] = [];
    }
    $_SESSION['daab_forms'][$form] = [
        'token' => $token,
        'answer_hash' => hash_hmac('sha256', $answer, $token),
        'expires' => $expires,
    ];
    return [
        'token' => $token,
        'question' => $a . ' + ' . $b,
        'expires' => $expires,
    ];
}

function daab_csrf_normalize_form(string $form): string
{
    $form = strtolower(trim($form));
    $allowed = ['membership', 'complex-topics', 'feedback'];
    if (!in_array($form, $allowed, true)) {
        return '';
    }
    return $form;
}

function daab_csrf_fail(string $code): void
{
    http_response_code(400);
    echo $code;
    exit;
}

/**
 * Validate and consume the one-time CSRF + CAPTCHA pair for a form.
 */
function daab_csrf_require(string $form, string $token, string $captchaAnswer): void
{
    daab_csrf_boot();
    $form = daab_csrf_normalize_form($form);
    if ($form === '') {
        daab_csrf_fail('error:csrf');
    }
    $token = trim($token);
    $captchaAnswer = trim($captchaAnswer);
    if ($token === '' || !preg_match('/^[a-f0-9]{64}$/', $token)) {
        daab_csrf_fail('error:csrf');
    }
    if ($captchaAnswer === '' || !preg_match('/^-?\d{1,4}$/', $captchaAnswer)) {
        daab_csrf_fail('error:captcha');
    }
    $entry = $_SESSION['daab_forms'][$form] ?? null;
    unset($_SESSION['daab_forms'][$form]);
    if (!is_array($entry)) {
        daab_csrf_fail('error:csrf');
    }
    $expectedToken = (string) ($entry['token'] ?? '');
    $expires = (int) ($entry['expires'] ?? 0);
    $answerHash = (string) ($entry['answer_hash'] ?? '');
    if ($expectedToken === '' || !hash_equals($expectedToken, $token)) {
        daab_csrf_fail('error:csrf');
    }
    if ($expires < time()) {
        daab_csrf_fail('error:csrf');
    }
    $givenHash = hash_hmac('sha256', $captchaAnswer, $token);
    if ($answerHash === '' || !hash_equals($answerHash, $givenHash)) {
        daab_csrf_fail('error:captcha');
    }
}
