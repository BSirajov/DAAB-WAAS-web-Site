<?php
/** Forum 2026 participant registration is closed. */
http_response_code(410);
header('Content-Type: text/plain; charset=UTF-8');
header('Cache-Control: no-store');
echo 'error:closed';
