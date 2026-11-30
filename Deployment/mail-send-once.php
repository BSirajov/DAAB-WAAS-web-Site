<?php
/**
 * One-time send lock, IP rate limit, and request-size guard for public mail endpoints.
 */
declare(strict_types=1);

function daab_mail_send_path(string $key): string
{
    $safe = hash('sha256', $key);
    return rtrim(sys_get_temp_dir(), DIRECTORY_SEPARATOR) . DIRECTORY_SEPARATOR . 'daab-mail-' . $safe;
}

function daab_claim_mail_send(string $key): bool
{
    $path = daab_mail_send_path($key);
    $handle = @fopen($path, 'c+');
    if ($handle === false) {
        return true;
    }
    if (!flock($handle, LOCK_EX)) {
        fclose($handle);
        return true;
    }
    $previous = (int) trim((string) stream_get_contents($handle));
    $now = time();
    if ($previous > 0 && ($now - $previous) < 180) {
        flock($handle, LOCK_UN);
        fclose($handle);
        return false;
    }
    ftruncate($handle, 0);
    rewind($handle);
    fwrite($handle, (string) $now);
    fflush($handle);
    flock($handle, LOCK_UN);
    fclose($handle);
    return true;
}

function daab_release_mail_send(string $key): void
{
    $path = daab_mail_send_path($key);
    if (is_file($path)) {
        @unlink($path);
    }
}

function daab_mail_client_ip(): string
{
    $ip = (string) ($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0');
    $ip = preg_replace('/[^0-9a-fA-F:.]/', '', $ip) ?: '0.0.0.0';
    return $ip;
}

/**
 * Reject oversized POSTs early (before parsing large uploads into memory).
 */
function daab_mail_reject_oversized(int $maxBytes): void
{
    $declared = isset($_SERVER['CONTENT_LENGTH']) ? (int) $_SERVER['CONTENT_LENGTH'] : 0;
    if ($declared > $maxBytes) {
        http_response_code(413);
        echo 'error:too_large';
        exit;
    }
}

/**
 * Sliding-window IP rate limit for a named mail bucket.
 * Fail-open if the temp lock file cannot be used.
 */
function daab_mail_rate_limit(string $bucket, int $maxPerWindow = 8, int $windowSeconds = 600): void
{
    $ip = daab_mail_client_ip();
    $path = daab_mail_send_path('rate:' . $bucket . ':' . $ip);
    $handle = @fopen($path, 'c+');
    if ($handle === false) {
        return;
    }
    if (!flock($handle, LOCK_EX)) {
        fclose($handle);
        return;
    }
    $raw = trim((string) stream_get_contents($handle));
    $now = time();
    $cuts = [];
    if ($raw !== '') {
        foreach (explode(',', $raw) as $stamp) {
            $stamp = (int) $stamp;
            if ($stamp > 0 && ($now - $stamp) < $windowSeconds) {
                $cuts[] = $stamp;
            }
        }
    }
    if (count($cuts) >= $maxPerWindow) {
        flock($handle, LOCK_UN);
        fclose($handle);
        http_response_code(429);
        header('Retry-After: ' . (string) $windowSeconds);
        echo 'error:rate';
        exit;
    }
    $cuts[] = $now;
    ftruncate($handle, 0);
    rewind($handle);
    fwrite($handle, implode(',', $cuts));
    fflush($handle);
    flock($handle, LOCK_UN);
    fclose($handle);
}

/**
 * Shared entry guard for public mail handlers.
 */
function daab_mail_guard_request(string $bucket, int $maxBytes, int $maxPerWindow = 8, int $windowSeconds = 600): void
{
    daab_mail_reject_oversized($maxBytes);
    daab_mail_rate_limit($bucket, $maxPerWindow, $windowSeconds);
    // Also cap total mail traffic from one IP across all public forms.
    daab_mail_rate_limit('all-mail', 20, $windowSeconds);
}
