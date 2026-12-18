#!/usr/bin/env bash
set -euo pipefail

# Download Gaia DR4 regional extracts with both radial-velocity fields.
# Existing gaia-dr4-regional/ files and all .cache catalogs remain untouched.

BASE_URL="https://gea.esac.esa.int/tap-server/tap/sync"
OUTPUT_ROOT="gaia-dr4-regional-rv"
MAXREC="3000000"

mkdir -p "$OUTPUT_ROOT"

write_query() {
    local path="$1"
    local predicate="$2"
    local magnitude="$3"

    cat > "$path" <<EOF
SELECT
    source_id,
    ref_epoch,
    ra,
    dec,
    pmra,
    pmdec,
    parallax,
    radial_velocity,
    rv_used_in_astrometry,
    phot_g_mean_mag,
    phot_bp_mean_mag,
    phot_rp_mean_mag,
    ruwe,
    astrometric_gof_al,
    astrometric_params,
    unreliable_astrometry
FROM gaiadr4.gaia_source
WHERE $predicate
AND phot_g_mean_mag <= $magnitude
AND ra IS NOT NULL
AND dec IS NOT NULL
EOF
}

tap_csv() {
    local query_file="$1"
    local output_file="$2"
    local label="$3"

    local http_code
    if ! http_code=$(curl \
        --silent \
        --show-error \
        --fail-with-body \
        --retry 2 \
        --retry-delay 3 \
        --connect-timeout 30 \
        --max-time 600 \
        --output "$output_file" \
        --write-out "%{http_code}" \
        --data-urlencode "REQUEST=doQuery" \
        --data-urlencode "LANG=ADQL" \
        --data-urlencode "FORMAT=csv" \
        --data-urlencode "MAXREC=$MAXREC" \
        --data-urlencode "QUERY@$query_file" \
        "$BASE_URL"); then
        echo "ERROR: Gaia TAP request failed: $label" >&2
        return 1
    fi

    if [[ "$http_code" != "200" ]]; then
        echo "ERROR: HTTP $http_code for $label" >&2
        return 1
    fi
}

csv_data_rows() {
    python3 - "$1" <<'PY'
import csv
import sys

with open(sys.argv[1], newline="", encoding="utf-8-sig") as stream:
    reader = csv.reader(stream)
    next(reader, None)
    print(sum(1 for _ in reader))
PY
}

csv_count_value() {
    python3 - "$1" <<'PY'
import csv
import sys

with open(sys.argv[1], newline="", encoding="utf-8-sig") as stream:
    rows = list(csv.DictReader(stream))
if len(rows) != 1:
    raise SystemExit(f"Expected one COUNT(*) row, received {len(rows)}")
row = rows[0]
if len(row) != 1:
    raise SystemExit(f"Unexpected COUNT(*) response columns: {list(row)}")
print(int(next(iter(row.values()))))
PY
}

download_checked() {
    local query_file="$1"
    local csv_file="$2"
    local label="$3"
    local count_query="${query_file%.adql}.count.adql"
    local count_csv="${csv_file}.count.part"
    local data_part="${csv_file}.part"

    # Reuse the exact WHERE clause from the data query for an independent count.
    python3 - "$query_file" "$count_query" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1]).read_text(encoding="utf-8")
where = source[source.upper().index("WHERE "):]
where = where.rstrip().rstrip(";")
Path(sys.argv[2]).write_text(
    "SELECT COUNT(*) AS source_count\nFROM gaiadr4.gaia_source\n" + where + "\n",
    encoding="utf-8",
)
PY

    echo
    echo "[$label] Checking archive count..."
    tap_csv "$count_query" "$count_csv" "$label count"
    local expected
    expected=$(csv_count_value "$count_csv")
    rm -f "$count_csv"
    echo "Archive count: $expected"

    echo "[$label] Downloading CSV..."
    tap_csv "$query_file" "$data_part" "$label data"

    local header
    header=$(head -n 1 "$data_part")
    for field in source_id ref_epoch ra dec radial_velocity rv_used_in_astrometry; do
        if [[ "$header" != *"$field"* ]]; then
            echo "ERROR: Missing expected CSV column '$field' in $label" >&2
            head -n 5 "$data_part" >&2
            rm -f "$data_part"
            return 1
        fi
    done

    local actual
    actual=$(csv_data_rows "$data_part")
    if [[ "$actual" -ne "$expected" ]]; then
        echo "ERROR: Row-count mismatch for $label: archive=$expected CSV=$actual" >&2
        rm -f "$data_part"
        return 1
    fi

    mv "$data_part" "$csv_file"
    echo "Verified rows: $actual"
    echo "Saved: $csv_file ($(du -h "$csv_file" | cut -f1))"
}

declare -a REGIONS=(
    "galactic-center|266.4051|-28.9362"
    "galactic-anticenter|86.4040|28.9362"
    "north-pole|192.8595|27.1283"
    "south-pole|12.8595|-27.1283"
)

declare -a MAGNITUDES=(14 16 18)

for magnitude in "${MAGNITUDES[@]}"; do
    mag_dir="$OUTPUT_ROOT/g${magnitude}"
    mkdir -p "$mag_dir"

    for entry in "${REGIONS[@]}"; do
        IFS='|' read -r name ra dec <<< "$entry"

        if [[ "$name" == "galactic-center" && "$magnitude" -eq 18 ]]; then
            # The dense G18 Galactic-center region previously exceeded the
            # TAP execution limit as one query. Download four RA partitions.
            parts_dir="$mag_dir/galactic-center-parts"
            mkdir -p "$parts_dir"

            declare -a BANDS=(
                "265.8|266.1"
                "266.1|266.4"
                "266.4|266.7"
                "266.7|267.0"
            )

            part_index=0
            for band in "${BANDS[@]}"; do
                IFS='|' read -r ra_min ra_max <<< "$band"
                part_name="galactic-center-g18-part${part_index}"
                part_query="$parts_dir/${part_name}.adql"
                part_csv="$parts_dir/${part_name}.csv"
                predicate="1 = CONTAINS(POINT('ICRS', ra, dec), CIRCLE('ICRS', $ra, $dec, 0.5)) AND ra >= $ra_min AND ra < $ra_max"
                write_query "$part_query" "$predicate" "$magnitude"
                download_checked "$part_query" "$part_csv" "$part_name"
                part_index=$((part_index + 1))
            done

            combined_query="$mag_dir/galactic-center.adql"
            combined_csv="$mag_dir/galactic-center.csv"
            write_query "$combined_query" \
                "1 = CONTAINS(POINT('ICRS', ra, dec), CIRCLE('ICRS', $ra, $dec, 0.5)) AND ((ra >= 265.8 AND ra < 266.1) OR (ra >= 266.1 AND ra < 266.4) OR (ra >= 266.4 AND ra < 266.7) OR (ra >= 266.7 AND ra < 267.0))" \
                "$magnitude"

            first_part="$parts_dir/galactic-center-g18-part0.csv"
            head -n 1 "$first_part" > "$combined_csv"
            for ((i=0; i<4; i++)); do
                tail -n +2 "$parts_dir/galactic-center-g18-part${i}.csv" >> "$combined_csv"
            done

            combined_rows=$(csv_data_rows "$combined_csv")
            part_rows=0
            for ((i=0; i<4; i++)); do
                rows=$(csv_data_rows "$parts_dir/galactic-center-g18-part${i}.csv")
                part_rows=$((part_rows + rows))
            done
            if [[ "$combined_rows" -ne "$part_rows" ]]; then
                echo "ERROR: Combined Galactic-center row count mismatch." >&2
                exit 1
            fi
            echo "Combined G18 Galactic-center rows: $combined_rows"
            echo "Saved: $combined_csv"
        else
            query_file="$mag_dir/${name}.adql"
            csv_file="$mag_dir/${name}.csv"
            predicate="1 = CONTAINS(POINT('ICRS', ra, dec), CIRCLE('ICRS', $ra, $dec, 0.5))"
            write_query "$query_file" "$predicate" "$magnitude"
            download_checked "$query_file" "$csv_file" "${name}-g${magnitude}"
        fi
    done
done

echo
echo "=============================================="
echo "ALL RADIAL-VELOCITY REGIONAL EXPORTS VERIFIED"
echo "=============================================="
find "$OUTPUT_ROOT" -type f \( -name '*.csv' -o -name '*.adql' \) -print | sort
