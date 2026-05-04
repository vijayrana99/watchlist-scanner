The quantity shown in the table represents the top five rises or falls in broker holding quantities for each stock in that row. For example (B21 20.10K). Here, B21 represents broker number 21, and 20.10K is the quantity by which the broker's holding has risen in the selected timeframe.


Response:
{
    "broker": "35",
    "value": 4569
}

"broker" is the broker number. value is the number of quantity of that stock bought or sold. 

Request:
curl 'https://nepsealpha.com/sastoshare/dealers/filter/cumulative?fsk=1777548101115' \
  -H 'sec-ch-ua-full-version-list: "Google Chrome";v="147.0.7727.137", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.137"' \
  -H 'sec-ch-ua-platform: "Linux"' \
  -H 'Referer: https://nepsealpha.com/sastoshare/dealers/cumulative' \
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