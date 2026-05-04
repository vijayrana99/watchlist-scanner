Price history of its individual stocks.

Response Sample:
[
    {
        "volume": "20081",
        "close": "309.5",
        "date": "2026-04-30 14:59:59"
    },
    {
        "volume": "18742",
        "close": "308.7",
        "date": "2026-04-29 14:59:59"
    },
    ...
]


Request:
curl 'https://nepsealpha.com/sastoshare/tearsheet/filter/price-summary?fsk=1777831518851&symbol=ADBL' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6Impwb0FaRTk5bk4yNU84UmdCUjhzUUE9PSIsInZhbHVlIjoiNVVHR085SWVwaDdjZGtJb01lMWRnSllBNjROUHVKVVZyWGZzUlZsWmsydDNGQUU2SFRpWk55MlI4K2wwT0xmYkFjVm1tWUFsVVJ0UDVVMVRoazV3TGpueWdraHNVUU1hdFg0WGNYRjlUZUQzUFUxTHE0ZTVKOVpjVkZGalB5VzBQNFFNNkRpTVI5QklySWVET3J3a0VKVEVONGtBMGhjN3BmU1E4MVNRQjgrUzBjYXFGK25WVk4zVjBTbXVEZ2pWU0MvZkc5bmlwWFdKWnhLY2MxdDBOdE9rNUttRi9aWEVZd3o2dE5FRDE4WT0iLCJtYWMiOiJiZGE5N2FjZjA2NTc2NjYyMmE4MGMwYmU2NzA5YjcyOTFmMWJkZWFhNGU2NTUyMTYxYTk5ZWFlYjdmNmRkYTAyIiwidGFnIjoiIn0%3D; cf_clearance=GLHBZZds.XvqvpJNOzN62gVkmgNfhxyfyG4FoMs8de8-1777875591-1.2.1.1-fouvqZcVe1UZeBCytUto258jidjlsI4rHn_GMlLpFmancAxYBT9sgBG_M6EWvhZMSYMI0coq.RsalSM_sUzWPaOYkja1kjxibQx4FIFVIdV.UttVfEpbAmSWhhOX88t8dRZJ2X.gRBDtrST5mzryOtHu83FAqn.iKA.zoCzC9bVpH3D4iEbrhZiYhY6ERwNO5akmRj_t06ov1Qs9l0YEP1hpAzW.O92Hk8Z6ll42CxvLp18bc3ZhEiPAb4cm8LzMCHnWHjbz9SULQd0NoxLFNQiqsRISmy99YqTcMV2dbNeeRNENx15859PeMA0YUcexJHzZBMmR74FnHuJxp8UhZdKOLouCiO6fq2NVIgo8Oi2ozDYLHAIJc.kpuLlGqd61N3kLwdZ.rbuPhIlfVGcPoFHg33X8O_gkgvjzcgGviPU; nepsealpha_session=eyJpdiI6ImpOZnZNcjNPdWxFVVR2OStIMUlQU3c9PSIsInZhbHVlIjoiVW9IUkNmcDY3a1dycEtFK0swOHlZbk9NT25lc0ZJRzcwVzNTcDBQOXNleVhvdjBzcjEvYzdTWklCQmFWTCtoZFdMd2toQThlUkJ4UnBiTWFSYTk2MXFyMnYyV3lXdlJEQnpOMDROUVUvdGpaMnpCYlRDMGVYamU5SktNajVLR0QiLCJtYWMiOiJlZmJjM2Y3ZTZhMzU0ZWJlOTMxNmE4NDFlY2IwM2I4NGQ4MGQyZDljOTQxMGU4ZTJmNTY3YjJiNmE4NmE5MjlmIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/tearsheet/ADBL' \
  -H 'sec-ch-ua: "Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"' \
  -H 'sec-ch-ua-arch: "x86"' \
  -H 'sec-ch-ua-bitness: "64"' \
  -H 'sec-ch-ua-full-version: "147.0.7727.137"' \
  -H 'sec-ch-ua-full-version-list: "Google Chrome";v="147.0.7727.137", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.137"' \
  -H 'sec-ch-ua-mobile: ?0' \
  -H 'sec-ch-ua-model: ""' \
  -H 'sec-ch-ua-platform: "Linux"' \
  -H 'sec-ch-ua-platform-version: ""' \
  -H 'sec-fetch-dest: empty' \
  -H 'sec-fetch-mode: cors' \
  -H 'sec-fetch-site: same-origin' \
  -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36' \
  -H 'x-requested-with: XMLHttpRequest'


  Stock Fundamentals Details:

  Request:
  curl 'https://nepsealpha.com/ajax/signals/ADBL?fsk=1777831518851' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6Impwb0FaRTk5bk4yNU84UmdCUjhzUUE9PSIsInZhbHVlIjoiNVVHR085SWVwaDdjZGtJb01lMWRnSllBNjROUHVKVVZyWGZzUlZsWmsydDNGQUU2SFRpWk55MlI4K2wwT0xmYkFjVm1tWUFsVVJ0UDVVMVRoazV3TGpueWdraHNVUU1hdFg0WGNYRjlUZUQzUFUxTHE0ZTVKOVpjVkZGalB5VzBQNFFNNkRpTVI5QklySWVET3J3a0VKVEVONGtBMGhjN3BmU1E4MVNRQjgrUzBjYXFGK25WVk4zVjBTbXVEZ2pWU0MvZkc5bmlwWFdKWnhLY2MxdDBOdE9rNUttRi9aWEVZd3o2dE5FRDE4WT0iLCJtYWMiOiJiZGE5N2FjZjA2NTc2NjYyMmE4MGMwYmU2NzA5YjcyOTFmMWJkZWFhNGU2NTUyMTYxYTk5ZWFlYjdmNmRkYTAyIiwidGFnIjoiIn0%3D; cf_clearance=GLHBZZds.XvqvpJNOzN62gVkmgNfhxyfyG4FoMs8de8-1777875591-1.2.1.1-fouvqZcVe1UZeBCytUto258jidjlsI4rHn_GMlLpFmancAxYBT9sgBG_M6EWvhZMSYMI0coq.RsalSM_sUzWPaOYkja1kjxibQx4FIFVIdV.UttVfEpbAmSWhhOX88t8dRZJ2X.gRBDtrST5mzryOtHu83FAqn.iKA.zoCzC9bVpH3D4iEbrhZiYhY6ERwNO5akmRj_t06ov1Qs9l0YEP1hpAzW.O92Hk8Z6ll42CxvLp18bc3ZhEiPAb4cm8LzMCHnWHjbz9SULQd0NoxLFNQiqsRISmy99YqTcMV2dbNeeRNENx15859PeMA0YUcexJHzZBMmR74FnHuJxp8UhZdKOLouCiO6fq2NVIgo8Oi2ozDYLHAIJc.kpuLlGqd61N3kLwdZ.rbuPhIlfVGcPoFHg33X8O_gkgvjzcgGviPU; nepsealpha_session=eyJpdiI6ImpOZnZNcjNPdWxFVVR2OStIMUlQU3c9PSIsInZhbHVlIjoiVW9IUkNmcDY3a1dycEtFK0swOHlZbk9NT25lc0ZJRzcwVzNTcDBQOXNleVhvdjBzcjEvYzdTWklCQmFWTCtoZFdMd2toQThlUkJ4UnBiTWFSYTk2MXFyMnYyV3lXdlJEQnpOMDROUVUvdGpaMnpCYlRDMGVYamU5SktNajVLR0QiLCJtYWMiOiJlZmJjM2Y3ZTZhMzU0ZWJlOTMxNmE4NDFlY2IwM2I4NGQ4MGQyZDljOTQxMGU4ZTJmNTY3YjJiNmE4NmE5MjlmIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/tearsheet/ADBL' \
  -H 'sec-ch-ua: "Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"' \
  -H 'sec-ch-ua-arch: "x86"' \
  -H 'sec-ch-ua-bitness: "64"' \
  -H 'sec-ch-ua-full-version: "147.0.7727.137"' \
  -H 'sec-ch-ua-full-version-list: "Google Chrome";v="147.0.7727.137", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.137"' \
  -H 'sec-ch-ua-mobile: ?0' \
  -H 'sec-ch-ua-model: ""' \
  -H 'sec-ch-ua-platform: "Linux"' \
  -H 'sec-ch-ua-platform-version: ""' \
  -H 'sec-fetch-dest: empty' \
  -H 'sec-fetch-mode: cors' \
  -H 'sec-fetch-site: same-origin' \
  -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36' \
  -H 'x-requested-with: XMLHttpRequest'

  Response:
  Response is a html content. Extract the information from it.

  {
    "html": "<style type=\"text\/css\">\n\t.bg-teal {\n\t\tbackground: #8BC34A;\n\t\tcolor: white;\n\t}\n\n\t.text-red {\n\t\tcolor: red;\n\t}\n\n\t.text-green {\n\t\tcolor: green;\n\t}\n<\/style>\n<div class=\"row\">\n\t<div class=\"col-md-12\">\n\t\t<div class=\"box\">\n\t\t\t<div class=\"box-header with-border\">\n\t\t\t\t<h3 class=\"box-title\">\n\t\t\t\t\t<i class=\"fa fa-signal\"><\/i> Stastical Performance\n\t\t\t\t<\/h3>\n\t\t\t<\/div>\n\t\t\t<div class=\"box-body table-responsive\">\n\t\t\t\t<table class=\"table table-hover table-striped table-bordered\">\n\t\t\t\t\t<thead>\n\t\t\t\t\t\t<tr class=\"bg-primary\">\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Alpha <sub>Anualized<\/sub><\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Beta 3 Month <\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Sharpe Ratio <sub>Anualized<\/sub><\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Daily VAR@95%CI<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">50D \u03c3<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">1 Year Yield<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">52 Weeks High\/Low<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">LTP<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">All Time High<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">All Time Low<\/th>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/thead>\n\t\t\t\t\t<tbody>\n\t\t\t\t\t\t<td>-6.81 %<\/td>\n\t\t\t\t\t\t<td>1.04<\/td>\n\t\t\t\t\t\t<td>-0.06<\/td>\n\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\t-2.31 %\n\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\tRs. 11.33\n\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<td>10.29 % <\/td>\n\t\t\t\t\t\t<td>NPR.334.90\/NPR.269.08<\/td>\n\t\t\t\t\t\t<td>NPR. 309.5<\/td>\n\t\t\t\t\t\t<td>NPR. 1082<\/td>\n\t\t\t\t\t\t<td>NPR. 101<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/tbody>\n\t\t\t\t<\/table>\n\t\t\t<\/div>\n\t\t<\/div>\n\t<\/div>\n<\/div>\n\n<div class=\"row\">\n\t<div class=\"col-md-6\">\n\t\t<div class=\"box\">\n\t\t\t<div class=\"box-header with-border\">\n\t\t\t\t<h3 class=\"box-title text-bold\">\n\t\t\t\t\t<i class=\"fa  fa-angle-double-right\"><\/i> Fundamental Signals\n\t\t\t\t<\/h3>\n\t\t\t<\/div>\n\t\t\t<div class=\"box-body table-responsive\">\n\t\t\t\t<table class=\"table table-hover table-striped table-bordered\">\n\t\t\t\t\t<thead>\n\t\t\t\t\t\t<tr class=\"bg-green\">\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Indicators<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">ADBL<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center text-nowrap\">Sector High<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center text-nowrap\">Sector Low<\/th>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/thead>\n\t\t\t\t\t<tbody>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"Price to Earnings Ratio\">PE <sub>TTM<\/sub><\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">8.48<\/td>\n\t\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\t\t368.00\n\t\t\t\t\t\t\t\t<sub>NICA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\t\t8.48\n\t\t\t\t\t\t\t\t<sub>ADBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"Price to Book Value\">PBV<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">1.15<\/td>\n\t\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\t\t2.92\n\t\t\t\t\t\t\t\t<sub>SCB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>\n\t\t\t\t\t\t\t\t0.98\n\t\t\t\t\t\t\t\t<sub>NBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"Return on equity\">ROE <sub>TTM<\/sub><\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">15.48 %<\/td>\n\t\t\t\t\t\t\t<td>15.66 %\n\t\t\t\t\t\t\t\t<sub>KBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>0.50 %\n\t\t\t\t\t\t\t\t<sub>NICA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"Price to sell Ratio\">PS <sub>TTM<\/sub><\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">1.64<\/td>\n\t\t\t\t\t\t\t<td>8.33\n\t\t\t\t\t\t\t\t<sub>SCB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>1.64\n\t\t\t\t\t\t\t\t<sub>ADBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"PE ratio to growth\">PEG <sub>(3-5) yrs<\/sub><\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">0.48<\/td>\n\t\t\t\t\t\t\t<td>6.02\n\t\t\t\t\t\t\t\t<sub>SBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>0.34\n\t\t\t\t\t\t\t\t<sub>PCBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\" title=\"Return on assets\">ROA <sub>TTM<\/sub><\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">1.40 %<\/td>\n\t\t\t\t\t\t\t<td>1.81 %\n\t\t\t\t\t\t\t\t<sub>SCB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>0.04 %\n\t\t\t\t\t\t\t\t<sub>NICA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Dividend Yield<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">4.20 %<\/td>\n\t\t\t\t\t\t\t<td>4.62 %\n\t\t\t\t\t\t\t\t<sub>LSL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>2.11 %\n\t\t\t\t\t\t\t\t<sub>SANIMA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Payout Ratio<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">35.62 %<\/td>\n\t\t\t\t\t\t\t<td>64.96 %\n\t\t\t\t\t\t\t\t<sub>SCB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>34.32 %\n\t\t\t\t\t\t\t\t<sub>PCBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">QOQ Earnings Growth<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">31.33 %<\/td>\n\t\t\t\t\t\t\t<td>142.65 %\n\t\t\t\t\t\t\t\t<sub>CZBIL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>0.77 %\n\t\t\t\t\t\t\t\t<sub>PCBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">YOY Earnings Growth<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">-24.42 %<\/td>\n\t\t\t\t\t\t\t<td>1,361.76 %\n\t\t\t\t\t\t\t\t<sub>KBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>0.34 %\n\t\t\t\t\t\t\t\t<sub>NBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Distance From Graham Number<\/td>\n\t\t\t\t\t\t\t<td  class=\"text-green text-nowrap\" >-34.08 %<\/td>\n\t\t\t\t\t\t\t<td  class=\"text-red\" >481.81 % <sub>NICA<\/sub><\/td>\n\t\t\t\t\t\t\t<td  class=\"text-green\" >-34.08 % <sub>ADBL<\/sub><\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Debt to Equity<\/td>\n\t\t\t\t\t\t\t<td class=\"text-nowrap\">9.41<\/td>\n\t\t\t\t\t\t\t<td>13.97\n\t\t\t\t\t\t\t\t<sub>NICA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>6.99\n\t\t\t\t\t\t\t\t<sub>SCB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/tbody>\n\t\t\t\t<\/table>\n\t\t\t<\/div>\n\t\t<\/div>\n\t<\/div>\n\t<div class=\"col-md-6\">\n\t\t<div class=\"box\">\n\t\t\t<div class=\"box-header with-border\">\n\t\t\t\t<h3 class=\"box-title\">\n\t\t\t\t\t<i class=\"fa  fa-angle-double-right\"><\/i> Technical Signals\n\t\t\t\t<\/h3>\n\t\t\t<\/div>\n\t\t\t<div class=\"box-body table-responsive\">\n\t\t\t\t<table class=\"table table-hover table-striped table-bordered\">\n\t\t\t\t\t<thead>\n\t\t\t\t\t\t<tr class=\"bg-teal\">\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Indicators<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">ADBL<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Sector High<\/th>\n\t\t\t\t\t\t\t<th class=\"text-bold text-center\">Sector Low<\/th>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/thead>\n\t\t\t\t\t<tbody>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">RSI 14<\/td>\n\t\t\t\t\t\t\t<td>44.71<\/td>\n\t\t\t\t\t\t\t<td>54.14\n\t\t\t\t\t\t\t\t<sub>NABIL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>35.78\n\t\t\t\t\t\t\t\t<sub>NIMBPO<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">MFI 14<\/td>\n\t\t\t\t\t\t\t<td>63.44<\/td>\n\t\t\t\t\t\t\t<td>63.44\n\t\t\t\t\t\t\t\t<sub>ADBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>18.75\n\t\t\t\t\t\t\t\t<sub>GBIME<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Price Relative Strength<\/td>\n\t\t\t\t\t\t\t<td>77.29 %<\/td>\n\t\t\t\t\t\t\t<td>96.81 %\n\t\t\t\t\t\t\t\t<sub>KBL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>63.35 %\n\t\t\t\t\t\t\t\t<sub>GBIME<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">%B<\/sub><\/td>\n\t\t\t\t\t\t\t<td>29 %<\/td>\n\t\t\t\t\t\t\t<td>66 %\n\t\t\t\t\t\t\t\t<sub>NABIL<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>7 %\n\t\t\t\t\t\t\t\t<sub>PRVU<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Stochastic 14<\/td>\n\t\t\t\t\t\t\t<td>39.67<\/td>\n\t\t\t\t\t\t\t<td>65.99\n\t\t\t\t\t\t\t\t<sub>SANIMA<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t<td>4.35\n\t\t\t\t\t\t\t\t<sub>NIMB<\/sub>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">MACD<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\"><span class='text-red'>Bearish<\/span><\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">SMA 10<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\"><i class='fa  fa-sort-down zoom' style='color: red;' title='Price Below Moving Average'><\/i><\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">SMA 20<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\"> <i class='fa  fa-sort-down zoom' style='color: red;' title='Price Below Moving Average'><\/i> <\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">SMA 50<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\"> <i class='fa  fa-sort-down zoom' style='color: red;' title='Price Below Moving Average'><\/i> <\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">SMA 200<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\"> <i class='fa  fa-sort-up zoom' style='color: green;' title='Price Above Moving Average'><\/i> <\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">Volume Trend<\/td>\n\t\t\t\t\t\t\t\t\t\t\t\t\t\t<td colspan=\"3\" style=\"color: red;\" title=\"Trending Down\">\n\t\t\t\t\t\t\t\t<i class=\"fa   fa-signal zoom\" style=\"transform: scaleX(-1);\"><\/i>\n\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t\t\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t\t<tr>\n\t\t\t\t\t\t\t<td class=\"text-bold\">3M Price Tend<\/td>\n\t\t\t\t\t\t\t<td colspan=\"3\" title=\"MEAN REVERTING\">\n\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<i class=\"fa  fa-area-chart zoom\"><\/i>\n\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<\/td>\n\t\t\t\t\t\t<\/tr>\n\t\t\t\t\t<\/tbody>\n\t\t\t\t<\/table>\n\t\t\t<\/div>\n\t\t<\/div>\n\t<\/div>\n<\/div>"
}




  Price Performance:
  curl 'https://nepsealpha.com/sastoshare/tearsheet/filter/price-performance?fsk=1777831518851&symbol=ADBL&sector=BANKING' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6Impwb0FaRTk5bk4yNU84UmdCUjhzUUE9PSIsInZhbHVlIjoiNVVHR085SWVwaDdjZGtJb01lMWRnSllBNjROUHVKVVZyWGZzUlZsWmsydDNGQUU2SFRpWk55MlI4K2wwT0xmYkFjVm1tWUFsVVJ0UDVVMVRoazV3TGpueWdraHNVUU1hdFg0WGNYRjlUZUQzUFUxTHE0ZTVKOVpjVkZGalB5VzBQNFFNNkRpTVI5QklySWVET3J3a0VKVEVONGtBMGhjN3BmU1E4MVNRQjgrUzBjYXFGK25WVk4zVjBTbXVEZ2pWU0MvZkc5bmlwWFdKWnhLY2MxdDBOdE9rNUttRi9aWEVZd3o2dE5FRDE4WT0iLCJtYWMiOiJiZGE5N2FjZjA2NTc2NjYyMmE4MGMwYmU2NzA5YjcyOTFmMWJkZWFhNGU2NTUyMTYxYTk5ZWFlYjdmNmRkYTAyIiwidGFnIjoiIn0%3D; cf_clearance=GLHBZZds.XvqvpJNOzN62gVkmgNfhxyfyG4FoMs8de8-1777875591-1.2.1.1-fouvqZcVe1UZeBCytUto258jidjlsI4rHn_GMlLpFmancAxYBT9sgBG_M6EWvhZMSYMI0coq.RsalSM_sUzWPaOYkja1kjxibQx4FIFVIdV.UttVfEpbAmSWhhOX88t8dRZJ2X.gRBDtrST5mzryOtHu83FAqn.iKA.zoCzC9bVpH3D4iEbrhZiYhY6ERwNO5akmRj_t06ov1Qs9l0YEP1hpAzW.O92Hk8Z6ll42CxvLp18bc3ZhEiPAb4cm8LzMCHnWHjbz9SULQd0NoxLFNQiqsRISmy99YqTcMV2dbNeeRNENx15859PeMA0YUcexJHzZBMmR74FnHuJxp8UhZdKOLouCiO6fq2NVIgo8Oi2ozDYLHAIJc.kpuLlGqd61N3kLwdZ.rbuPhIlfVGcPoFHg33X8O_gkgvjzcgGviPU; nepsealpha_session=eyJpdiI6ImpOZnZNcjNPdWxFVVR2OStIMUlQU3c9PSIsInZhbHVlIjoiVW9IUkNmcDY3a1dycEtFK0swOHlZbk9NT25lc0ZJRzcwVzNTcDBQOXNleVhvdjBzcjEvYzdTWklCQmFWTCtoZFdMd2toQThlUkJ4UnBiTWFSYTk2MXFyMnYyV3lXdlJEQnpOMDROUVUvdGpaMnpCYlRDMGVYamU5SktNajVLR0QiLCJtYWMiOiJlZmJjM2Y3ZTZhMzU0ZWJlOTMxNmE4NDFlY2IwM2I4NGQ4MGQyZDljOTQxMGU4ZTJmNTY3YjJiNmE4NmE5MjlmIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/tearsheet/ADBL' \
  -H 'sec-ch-ua: "Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"' \
  -H 'sec-ch-ua-arch: "x86"' \
  -H 'sec-ch-ua-bitness: "64"' \
  -H 'sec-ch-ua-full-version: "147.0.7727.137"' \
  -H 'sec-ch-ua-full-version-list: "Google Chrome";v="147.0.7727.137", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.137"' \
  -H 'sec-ch-ua-mobile: ?0' \
  -H 'sec-ch-ua-model: ""' \
  -H 'sec-ch-ua-platform: "Linux"' \
  -H 'sec-ch-ua-platform-version: ""' \
  -H 'sec-fetch-dest: empty' \
  -H 'sec-fetch-mode: cors' \
  -H 'sec-fetch-site: same-origin' \
  -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36' \
  -H 'x-requested-with: XMLHttpRequest'

  Response:
  {
    "monthly_trend": [
        {
            "id": 1,
            "symbol": "ADBL",
            "one_month_return": "-2.0569620253165",
            "three_month_return": "3.8242200603824",
            "six_month_return": "1.4472222222228",
            "one_year_return": "13.871913195311",
            "last_trading_days": "2026-04-30",
            "two_year_return": "37.143963541667",
            "five_year_return": "-4.9825218632087",
            "today_return": "0.25915127955945",
            "one_week_return": "-0.80128205128205"
        },
        {.....}