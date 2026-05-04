Values to check for promoter lock: end_of_lock_period

Only include stocks' end_of_lock_period that is greater than 6 months from analysis date. Include it in the ai analysis payload.



Request:
curl 'https://nepsealpha.com/sastoshare/ajax/promoter_lock?fsk=1777548101115' \
  -H 'sec-ch-ua-full-version-list: "Google Chrome";v="147.0.7727.137", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.137"' \
  -H 'sec-ch-ua-platform: "Linux"' \
  -H 'Referer: https://nepsealpha.com/sastoshare/promoter-lock' \
  -H 'sec-ch-ua: "Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"' \
  -H 'sec-ch-ua-bitness: "64"' \
  -H 'sec-ch-ua-model: ""' \
  -H 'sec-ch-ua-mobile: ?0' \
  -H 'sec-ch-ua-arch: "x86"' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'sec-ch-ua-full-version: "147.0.7727.137"' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'User-Agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36' \
  -H 'sec-ch-ua-platform-version: ""'


Example Response:
{
        "symbol": "SIPD",
        "listed_date": "2026-04-09",
        "public_holding": "0.3265",
        "promoter_holding": "0.6735",
        "end_of_lock_period": "2029-03-18",
        "price_before_1_month": null,
        "price_after_1_month": null,
        "mf_lock_date": "2026-09-18",
        "master_data": {
            "symbol": "SIPD",
            "shares_outstnading": "9800000"
        },
        "price": {
            "symbol": "SIPD",
            "close": 974
        },
        "stockinfo": {
            "symbol": "SIPD",
            "formatted_sector": "HYDROPOWER"
        }
    },



