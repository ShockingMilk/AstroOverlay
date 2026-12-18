#!/usr/bin/env bash
set -euo pipefail

BASE_URL="https://gea.esac.esa.int/tap-server/tap/sync"
OUTPUT_DIR="gaia-dr4-regional"

mkdir -p "$OUTPUT_DIR"

download_region() {
    local name="$1"
    local ra="$2"
    local dec="$3"

    local query_file="$OUTPUT_DIR/gaia-dr4-${name}.adql"
    local csv_file="$OUTPUT_DIR/gaia-dr4-${name}.csv"
    local temp_file="${csv_file}.part"

    echo
    echo "========================================"
    echo "Downloading: $name"
    echo "Center: RA=$ra Dec=$dec"
    echo "========================================"

    cat > "$query_file" <<EOF
SELECT
    source_id,
    ref_epoch,
    ra,
    dec,
    pmra,
    pmdec,
    parallax,
    phot_g_mean_mag,
    phot_bp_mean_mag,
    phot_rp_mean_mag,
    ruwe,
    astrometric_gof_al,
    astrometric_params,
    unreliable_astrometry
FROM gaiadr4.gaia_source
WHERE 1 = CONTAINS(
    POINT('ICRS', ra, dec),
    CIRCLE('ICRS', $ra, $dec, 0.5)
)
AND phot_g_mean_mag <= 14
AND ra IS NOT NULL
AND dec IS NOT NULL
EOF

    echo "Submitting Gaia TAP query..."

    local http_code

    if ! http_code=$(curl \
        --silent \
        --show-error \
        --fail-with-body \
        --retry 2 \
        --retry-delay 3 \
        --connect-timeout 30 \
        --max-time 600 \
        --output "$temp_file" \
        --write-out "%{http_code}" \
        --data-urlencode "REQUEST=doQuery" \
        --data-urlencode "LANG=ADQL" \
        --data-urlencode "FORMAT=csv" \
        --data-urlencode "MAXREC=3000000" \
        --data-urlencode "QUERY@$query_file" \
        "$BASE_URL"); then

        echo "ERROR: Gaia query failed for $name."
        rm -f "$temp_file"
        return 1
    fi

    if [[ "$http_code" != "200" ]]; then
        echo "ERROR: HTTP $http_code returned for $name."
        rm -f "$temp_file"
        return 1
    fi

    local header
    header=$(head -n 1 "$temp_file")

    if [[ "$header" != *source_id* ||
          "$header" != *ref_epoch* ||
          "$header" != *ra* ||
          "$header" != *dec* ]]; then
        echo "ERROR: Response does not look like a Gaia CSV."
        echo "Response preview:"
        head -n 10 "$temp_file"
        rm -f "$temp_file"
        return 1
    fi

    mv "$temp_file" "$csv_file"

    local rows
    rows=$(($(wc -l < "$csv_file") - 1))

    echo "Download successful!"
    echo "HTTP status: $http_code"
    echo "Stars downloaded: $rows"
    echo "CSV size: $(du -h "$csv_file" | cut -f1)"
    echo "CSV: $csv_file"
    echo "Query: $query_file"
}

download_region "galactic-center" 266.4051 -28.9362
download_region "galactic-anticenter" 86.4040 28.9362
download_region "north-pole" 192.8595 27.1283
download_region "south-pole" 12.8595 -27.1283

echo
echo "========================================"
echo "ALL REGIONAL DOWNLOADS COMPLETED"
echo "========================================"

ls -lh "$OUTPUT_DIR"

