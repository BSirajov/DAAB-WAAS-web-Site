<?php
/**
 * Forum 2026 participant registration mail handler.
 * Included from az/forum/2026/mail.php and en/forum/2026/mail.php
 * (set DAAB_APPLICATION_MAIL_LOCALE first).
 *
 * Distinct from mail-application-send.php so submissions are clearly
 * Forum 2026 participant registrations, not membership applications.
 */
declare(strict_types=1);

/* Participant registration for Forum 2026 is closed. Keep this guard even if a thin wrapper is bypassed. */
http_response_code(410);
header('Content-Type: text/plain; charset=UTF-8');
header('Cache-Control: no-store');
echo 'error:closed';
exit;

require_once __DIR__ . '/mail-input-safety.php';

header('Content-Type: text/plain; charset=UTF-8');

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    http_response_code(405);
    echo 'error';
    exit;
}

$locale = defined('DAAB_APPLICATION_MAIL_LOCALE') ? DAAB_APPLICATION_MAIL_LOCALE : 'en';
$isAz = $locale === 'az';

function daab_forum_mail_field(string $key): string
{
    if (!isset($_POST[$key])) {
        return '';
    }
    $value = $_POST[$key];
    if (is_array($value)) {
        $value = implode(', ', array_map('strval', $value));
    }
    $value = trim((string) $value);
    return str_replace(["\0", "\r"], '', $value);
}

function daab_forum_mail_line(string $label, string $value): string
{
    $value = trim($value);
    if ($value === '') {
        return '';
    }
    return $label . ': ' . $value . "\n";
}

function daab_forum_mail_fail(string $code, int $status = 400): void
{
    http_response_code($status);
    echo $code;
    exit;
}

function daab_forum_safe_filename(string $name): string
{
    $name = str_replace(["\0", "\r", "\n"], '', $name);
    $name = basename($name);
    $name = preg_replace('/[^\w.\- ()\[\]]+/u', '_', $name) ?: 'attachment';
    if (strlen($name) > 140) {
        $ext = pathinfo($name, PATHINFO_EXTENSION);
        $base = substr((string) pathinfo($name, PATHINFO_FILENAME), 0, 110);
        $name = $ext !== '' ? $base . '.' . $ext : $base;
    }
    return $name;
}

function daab_forum_read_upload(string $key, string $kind, array $extensions, array $mimes, int $maxBytes): array
{
    if (!isset($_FILES[$key]) || !is_array($_FILES[$key])) {
        daab_forum_mail_fail('error:' . $kind . '_missing');
    }
    $file = $_FILES[$key];
    $error = (int) ($file['error'] ?? UPLOAD_ERR_NO_FILE);
    $tmp = (string) ($file['tmp_name'] ?? '');
    if ($error === UPLOAD_ERR_NO_FILE || $tmp === '') {
        daab_forum_mail_fail('error:' . $kind . '_missing');
    }
    if ($error === UPLOAD_ERR_INI_SIZE || $error === UPLOAD_ERR_FORM_SIZE) {
        daab_forum_mail_fail('error:' . $kind . '_size');
    }
    if ($error !== UPLOAD_ERR_OK || !is_uploaded_file($tmp)) {
        daab_forum_mail_fail('error:' . $kind . '_invalid');
    }
    $size = (int) ($file['size'] ?? 0);
    if ($size <= 0 || $size > $maxBytes) {
        daab_forum_mail_fail('error:' . $kind . '_size');
    }
    $name = daab_forum_safe_filename((string) ($file['name'] ?? 'attachment'));
    $ext = strtolower((string) pathinfo($name, PATHINFO_EXTENSION));
    if (!in_array($ext, $extensions, true)) {
        daab_forum_mail_fail('error:' . $kind . '_type');
    }
    $detected = '';
    if (class_exists('finfo')) {
        $finfo = new finfo(FILEINFO_MIME_TYPE);
        $detected = (string) $finfo->file($tmp);
    }
    $docxZip = $kind === 'cv' && $ext === 'docx' && in_array($detected, ['application/zip', 'application/x-zip-compressed'], true);
    if (
        $detected !== ''
        && $detected !== 'application/octet-stream'
        && !in_array($detected, $mimes, true)
        && !$docxZip
    ) {
        daab_forum_mail_fail('error:' . $kind . '_type');
    }
    if ($kind === 'photo') {
        $info = @getimagesize($tmp);
        if ($info === false) {
            daab_forum_mail_fail('error:' . $kind . '_type');
        }
    }
    $data = file_get_contents($tmp);
    if ($data === false || $data === '') {
        daab_forum_mail_fail('error:' . $kind . '_invalid');
    }
    if (daab_input_file_blocked((string) ($file['name'] ?? ''), $data, $ext)) {
        daab_forum_mail_fail('error:' . $kind . '_invalid');
    }
    $mime = in_array($detected, $mimes, true) ? $detected : $mimes[0];
    return [
        'name' => $name,
        'type' => $mime,
        'data' => $data,
    ];
}

function daab_forum_attachment_headers(array $attachment): string
{
    $ascii = preg_replace('/[^\x20-\x7E]/', '_', $attachment['name']) ?: 'attachment';
    $encoded = rawurlencode($attachment['name']);
    return 'Content-Type: ' . $attachment['type'] . '; name="' . $ascii . "\"\r\n"
        . "Content-Transfer-Encoding: base64\r\n"
        . 'Content-Disposition: attachment; filename="' . $ascii . '"; filename*=UTF-8\'\'' . $encoded . "\r\n\r\n";
}

$honeypot = daab_forum_mail_field('website');
if ($honeypot !== '') {
    http_response_code(200);
    echo 'success';
    exit;
}

$email = daab_forum_mail_field('email');
if (!daab_input_valid_email($email)) {
    daab_input_fail('error:email');
}

$privacyConfirm = daab_forum_mail_field('privacy_confirm');
if ($privacyConfirm === '') {
    $privacyConfirm = daab_forum_mail_field('privacyconfirm');
}
if ($privacyConfirm === 'on') {
    $privacyConfirm = 'yes';
}
$privacyOk = in_array(strtolower($privacyConfirm), ['yes', 'true', '1', 'on'], true);
if (!$privacyOk) {
    http_response_code(400);
    echo 'error';
    exit;
}

$firstName = daab_forum_mail_field('first_name') ?: daab_forum_mail_field('name');
$lastName = daab_forum_mail_field('last_name') ?: daab_forum_mail_field('surname');
$fullName = daab_forum_mail_field('full_name');
if ($fullName === '') {
    $fullName = trim($firstName . ' ' . $lastName);
}

$city = daab_forum_mail_field('city');
if ($city === '') {
    $city = daab_forum_mail_field('city_manual');
}
$phoneFull = daab_forum_mail_field('phone_full');
if ($phoneFull === '') {
    $phoneCode = daab_forum_mail_field('phone_code');
    $phoneNumber = daab_forum_mail_field('phone_number');
    $phoneFull = trim($phoneCode . ' ' . $phoneNumber);
}
$fatherName = daab_forum_mail_field('father_name') ?: daab_forum_mail_field('fathername');
$dateOfBirth = daab_forum_mail_field('date_of_birth') ?: daab_forum_mail_field('dob');
$countryOfBirth = daab_forum_mail_field('country_of_birth') ?: daab_forum_mail_field('birthcountry');
$citizenship = daab_forum_mail_field('citizenship');
$genderRaw = strtolower(daab_forum_mail_field('gender'));
$gender = $genderRaw;
if ($genderRaw === 'male') {
    $gender = $isAz ? 'Kişi' : 'Male';
} elseif ($genderRaw === 'female') {
    $gender = $isAz ? 'Qadın' : 'Female';
}
$university = daab_forum_mail_field('university');
$degree = daab_forum_mail_field('degree');
$degreeInstitution = daab_forum_mail_field('degree_institution') ?: daab_forum_mail_field('deginst');
$academicTitle = daab_forum_mail_field('academic_title') ?: daab_forum_mail_field('title');
$titleInstitution = daab_forum_mail_field('title_institution') ?: daab_forum_mail_field('titinst');
$currentJob = daab_forum_mail_field('current_job') ?: daab_forum_mail_field('currentjob') ?: daab_forum_mail_field('affiliation');
$previousJobs = daab_forum_mail_field('previous_jobs') ?: daab_forum_mail_field('prevjobs');
$contributions = daab_forum_mail_field('contributions');
$sciFields = daab_forum_mail_field('sci_fields') ?: daab_forum_mail_field('sci');
$additionalInfo = daab_forum_mail_field('additional_info') ?: daab_forum_mail_field('addinfo');
$cvConfirm = daab_forum_mail_field('cv_confirm') ?: daab_forum_mail_field('cvconfirm');
if ($cvConfirm === 'on') {
    $cvConfirm = 'yes';
}

daab_input_guard(
    $email,
    [$firstName, $lastName, $fatherName, $fullName],
    [
        $fullName, $fatherName, $dateOfBirth, $countryOfBirth, $citizenship, $genderRaw,
        $city, $phoneFull, $university, $degree, $degreeInstitution, $academicTitle,
        $titleInstitution, $currentJob, $previousJobs, $contributions, $sciFields, $additionalInfo,
    ]
);

$cvAttachment = daab_forum_read_upload(
    'cv_file',
    'cv',
    ['pdf', 'docx'],
    ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
    8 * 1024 * 1024
);
$photoAttachment = daab_forum_read_upload(
    'photo_file',
    'photo',
    ['jpg', 'jpeg', 'png'],
    ['image/jpeg', 'image/png'],
    5 * 1024 * 1024
);

$subjectPrefix = $isAz ? 'Forum 2026 iştirakçı qeydiyyatı' : 'Forum 2026 participant registration';
$subject = $subjectPrefix . ($fullName !== '' ? ' — ' . $fullName : '');

$labels = $isAz
    ? [
        'full_name' => 'Ad, soyad',
        'father_name' => 'Atanızın adı',
        'date_of_birth' => 'Doğum tarixiniz',
        'country_of_birth' => 'Doğulduğunuz ölkə',
        'citizenship' => 'Vətəndaşlığınız',
        'gender' => 'Cinsiniz',
        'email' => 'E-məktub',
        'country' => 'Ölkə',
        'city' => 'Şəhər',
        'phone_full' => 'Telefon',
        'university' => 'Universitet',
        'degree' => 'Elmi dərəcə',
        'degree_institution' => 'Dərəcə verən müəssisə',
        'academic_title' => 'Elmi ad',
        'title_institution' => 'Elmi ad verən müəssisə',
        'current_job' => 'Hazırkı iş yeri',
        'previous_jobs' => 'Keçmiş iş yerləri',
        'contributions' => 'DAAB-a töhfələr',
        'sci_fields' => 'Elmi sahələr',
        'additional_info' => 'Əlavə məlumat',
        'cv_confirm' => 'CV təsdiqi',
        'cv_file' => 'CV faylı',
        'photo_file' => 'Foto faylı',
        'privacy_confirm' => 'Məxfilik bildirişi təsdiqi',
        'submitted_at' => 'Göndərilmə vaxtı',
        'page_url' => 'Səhifə',
        'form_kind' => 'Forma növü',
    ]
    : [
        'full_name' => 'Full name',
        'father_name' => 'Father’s name',
        'date_of_birth' => 'Date of birth',
        'country_of_birth' => 'Country of birth',
        'citizenship' => 'Citizenship',
        'gender' => 'Gender',
        'email' => 'Email',
        'country' => 'Country',
        'city' => 'City',
        'phone_full' => 'Phone',
        'university' => 'University',
        'degree' => 'Degree',
        'degree_institution' => 'Degree institution',
        'academic_title' => 'Academic title',
        'title_institution' => 'Title institution',
        'current_job' => 'Current position',
        'previous_jobs' => 'Previous positions',
        'contributions' => 'Contributions to WAAS',
        'sci_fields' => 'Scientific fields',
        'additional_info' => 'Additional information',
        'cv_confirm' => 'CV confirmation',
        'cv_file' => 'CV file',
        'photo_file' => 'Photo file',
        'privacy_confirm' => 'Privacy notice acknowledgment',
        'submitted_at' => 'Submitted at',
        'page_url' => 'Page URL',
        'form_kind' => 'Form kind',
    ];

$fields = [
    'full_name' => $fullName,
    'father_name' => $fatherName,
    'date_of_birth' => $dateOfBirth,
    'country_of_birth' => $countryOfBirth,
    'citizenship' => $citizenship,
    'gender' => $gender,
    'email' => $email,
    'country' => daab_forum_mail_field('country'),
    'city' => $city,
    'phone_full' => $phoneFull,
    'university' => $university,
    'degree' => $degree,
    'degree_institution' => $degreeInstitution,
    'academic_title' => $academicTitle,
    'title_institution' => $titleInstitution,
    'current_job' => $currentJob,
    'previous_jobs' => $previousJobs,
    'contributions' => $contributions,
    'sci_fields' => $sciFields,
    'additional_info' => $additionalInfo,
    'cv_confirm' => $cvConfirm,
    'cv_file' => $cvAttachment['name'],
    'photo_file' => $photoAttachment['name'],
    'privacy_confirm' => $privacyConfirm,
    'submitted_at' => gmdate('Y-m-d H:i:s') . ' UTC',
    'page_url' => daab_input_valid_url(daab_forum_mail_field('page_url')) ? daab_forum_mail_field('page_url') : '',
    'form_kind' => daab_forum_mail_field('form_kind') ?: 'forum-2026',
];

$body = ($isAz
    ? "Yeni Forum 2026 iştirakçı qeydiyyatı\n\n"
    : "New Forum 2026 participant registration\n\n");
foreach ($labels as $key => $label) {
    $line = daab_forum_mail_line($label, $fields[$key] ?? '');
    if ($line !== '') {
        $body .= $line;
    }
}

require_once __DIR__ . '/mail-send-once.php';
$mailOnceKey = strtolower($email) . "\n" . $fullName . "\nforum-2026";
if (!daab_claim_mail_send($mailOnceKey)) {
    echo 'success';
    exit;
}

$to = 'info@daab-waas.com';
$fromAddress = 'noreply@daab-waas.com';
$fromName = $isAz ? 'DAAB' : 'WAAS';
$boundary = '==DAAB_FORUM_' . bin2hex(random_bytes(12));
$headers = 'From: ' . $fromName . ' <' . $fromAddress . ">\r\n";
$headers .= 'Reply-To: ' . daab_input_header_name($fullName) . ' <' . $email . ">\r\n";
$headers .= "MIME-Version: 1.0\r\n";
$headers .= 'Content-Type: multipart/mixed; boundary="' . $boundary . "\"\r\n";

$message = '--' . $boundary . "\r\n";
$message .= "Content-Type: text/plain; charset=UTF-8\r\n";
$message .= "Content-Transfer-Encoding: 8bit\r\n\r\n";
$message .= $body . "\r\n";
foreach ([$cvAttachment, $photoAttachment] as $attachment) {
    $message .= '--' . $boundary . "\r\n";
    $message .= daab_forum_attachment_headers($attachment);
    $message .= chunk_split(base64_encode($attachment['data']));
}
$message .= '--' . $boundary . "--\r\n";

if (@mail($to, '=?UTF-8?B?' . base64_encode($subject) . '?=', $message, $headers)) {
    require_once __DIR__ . '/mail-registrations-csv.php';
    $csvRow = $fields;
    $csvRow['locale'] = $locale;
    $csvRow['form_kind'] = $fields['form_kind'] !== '' ? $fields['form_kind'] : 'forum-2026';
    $csvRow['received_at'] = gmdate('Y-m-d H:i:s') . ' UTC';
    $savedCv = daab_save_registration_upload('forum-2026', 'cv', $cvAttachment['name'], $cvAttachment['data']);
    $savedPhoto = daab_save_registration_upload('forum-2026', 'photo', $photoAttachment['name'], $photoAttachment['data']);
    if ($savedCv !== '') {
        $csvRow['cv_file'] = $savedCv;
    }
    if ($savedPhoto !== '') {
        $csvRow['photo_file'] = $savedPhoto;
    }
    daab_append_registration_csv('forum-2026', $csvRow);
    echo 'success';
} else {
    daab_release_mail_send($mailOnceKey);
    daab_forum_mail_fail('error:attach', 500);
}
