Top 10 broker picks:

Top 10 brokers:
58
42
34
45
57
49
17
39
38
48

Note: All data response size is too big. So, to get the top accumulation stock, we need to filter the data based on the broker id and sorting by the buy_amount"  in descending order and get first top 10 records. Similarly, for sell, we need to filter the data based on the broker id and sorting by the sell_amount" in descending order and get first top 10 records. We can safely ignore the rest of the data.

Daily:
curl 'https://nepsealpha.com/sastoshare/ajax/floorsheet/broker-picks?fsk=1777548101115&broker=58&selectedDateType=today' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; cf_clearance=R7lAWIRGpvYtbqDJowFDmrjrQX8ZTa7bEuHiqAOtE6I-1777604434-1.2.1.1-Yn4H55yVXz1Gx_DdoYgwvDJMXo6Ppyu9lhueXTr3apuKfBzwUoIqvuhCG6orS8K.ythokabym1.gaGA_7fZPRpU7hDfOMmv1jCGw_hP4qFZ5d8ajiRss5eGoM5nx0TQqPXOPg_YTxM4WMLBsPOQx8M4MCRd5g5blAP..EVEKKuEgpqCfQIYXIhQcFPd41RSs_qqJZMet1VspwXnBG3WiDQ1ZKbyFXTF7ZHiENwMLc1FobAUbByERJrjt1hsBOhuCVhHnlDkrKZXCn5e_wxr.atT2LhlPulfhR3bqUWVk.Po9RyrM72yix1CbRVpr1QKyIKHosq12JGAvO09S5cbr9gfRbJn5kkyqxMyznDsv4FSEuCgIX9g77NddjkMrIifd5O3UGDM_4AOO4zmPGH0K_BzfHBwLgNsKAheyVk5Rfis; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6ImxsOGFKYloxTlg0TVV4NksyWTg3U1E9PSIsInZhbHVlIjoiQ2NlVzJVY0owT2lycFdaTVoxQzR2bkUwekVSMXh0bzluRFFzNWRvWFRPNmROcVdYNFJnd09KdExyeTNHVXBGVmFrRS9tK1ZEWDR2WnRJcjlqWlFha1cxOW1MVHdZbXhyTXhQOTl2QmdwYUx1UnRxREFZcnNOSTFEaFROQ1k3SVZicGs3R3ZuNFh1OWdFWGRGVk92NDcyUlRCaE0vY2krcHdCTytyaWh3WXFYUi9WYzBVN3AwRkFwcER0K3NGcEhyZXAxMGd0ZlBvMEkrM1lrVTNmVUlpOFdZUGhNZllzR2RXb2IwQ2JoZXFvaz0iLCJtYWMiOiJmYmVhY2ViNjhhZGVlZGNlOTZmOTMxZjNhNWU1Y2MzNDc1YTUwMmE3NzgzZmE4YjI5YjJhMTcwOGU2N2NmNmIxIiwidGFnIjoiIn0%3D; nepsealpha_session=eyJpdiI6IkVHY2Jlc2x1RU5rRENRNDVZN2pBR2c9PSIsInZhbHVlIjoiRUJUY3BqNFd0Y0RVV3ZGYlpnMy8zTFdsTHUyRFhyOFpNMW5XeG1VeEFIRHUySmhQVmk0SGRicWk5ODNmVm5LaVY0VnBiUVdFc1h5QitTcHlvZkVZWVB0T0txZDJoakhHcm1HajRRNTN6RzdDc25MTHhGYVViMXlSaDZvallqd0siLCJtYWMiOiIxZDE3M2Y1OTQ3NmE0Zjk0MmUyNTk0ODg0MmU5MGI2MGUwODhlY2JmYWQ5ZjZhMjI0MWZkYjAzZGIxMTRiZWViIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/floorsheet/broker-picks' \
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

  1 Week:
  curl 'https://nepsealpha.com/sastoshare/ajax/floorsheet/broker-picks?fsk=1777548101115&broker=58&selectedDateType=week' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; cf_clearance=R7lAWIRGpvYtbqDJowFDmrjrQX8ZTa7bEuHiqAOtE6I-1777604434-1.2.1.1-Yn4H55yVXz1Gx_DdoYgwvDJMXo6Ppyu9lhueXTr3apuKfBzwUoIqvuhCG6orS8K.ythokabym1.gaGA_7fZPRpU7hDfOMmv1jCGw_hP4qFZ5d8ajiRss5eGoM5nx0TQqPXOPg_YTxM4WMLBsPOQx8M4MCRd5g5blAP..EVEKKuEgpqCfQIYXIhQcFPd41RSs_qqJZMet1VspwXnBG3WiDQ1ZKbyFXTF7ZHiENwMLc1FobAUbByERJrjt1hsBOhuCVhHnlDkrKZXCn5e_wxr.atT2LhlPulfhR3bqUWVk.Po9RyrM72yix1CbRVpr1QKyIKHosq12JGAvO09S5cbr9gfRbJn5kkyqxMyznDsv4FSEuCgIX9g77NddjkMrIifd5O3UGDM_4AOO4zmPGH0K_BzfHBwLgNsKAheyVk5Rfis; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6ImxsOGFKYloxTlg0TVV4NksyWTg3U1E9PSIsInZhbHVlIjoiQ2NlVzJVY0owT2lycFdaTVoxQzR2bkUwekVSMXh0bzluRFFzNWRvWFRPNmROcVdYNFJnd09KdExyeTNHVXBGVmFrRS9tK1ZEWDR2WnRJcjlqWlFha1cxOW1MVHdZbXhyTXhQOTl2QmdwYUx1UnRxREFZcnNOSTFEaFROQ1k3SVZicGs3R3ZuNFh1OWdFWGRGVk92NDcyUlRCaE0vY2krcHdCTytyaWh3WXFYUi9WYzBVN3AwRkFwcER0K3NGcEhyZXAxMGd0ZlBvMEkrM1lrVTNmVUlpOFdZUGhNZllzR2RXb2IwQ2JoZXFvaz0iLCJtYWMiOiJmYmVhY2ViNjhhZGVlZGNlOTZmOTMxZjNhNWU1Y2MzNDc1YTUwMmE3NzgzZmE4YjI5YjJhMTcwOGU2N2NmNmIxIiwidGFnIjoiIn0%3D; nepsealpha_session=eyJpdiI6IkVHY2Jlc2x1RU5rRENRNDVZN2pBR2c9PSIsInZhbHVlIjoiRUJUY3BqNFd0Y0RVV3ZGYlpnMy8zTFdsTHUyRFhyOFpNMW5XeG1VeEFIRHUySmhQVmk0SGRicWk5ODNmVm5LaVY0VnBiUVdFc1h5QitTcHlvZkVZWVB0T0txZDJoakhHcm1HajRRNTN6RzdDc25MTHhGYVViMXlSaDZvallqd0siLCJtYWMiOiIxZDE3M2Y1OTQ3NmE0Zjk0MmUyNTk0ODg0MmU5MGI2MGUwODhlY2JmYWQ5ZjZhMjI0MWZkYjAzZGIxMTRiZWViIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/floorsheet/broker-picks' \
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

  1 month:
  curl 'https://nepsealpha.com/sastoshare/ajax/floorsheet/broker-picks?fsk=1777548101115&broker=58&selectedDateType=month' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; cf_clearance=R7lAWIRGpvYtbqDJowFDmrjrQX8ZTa7bEuHiqAOtE6I-1777604434-1.2.1.1-Yn4H55yVXz1Gx_DdoYgwvDJMXo6Ppyu9lhueXTr3apuKfBzwUoIqvuhCG6orS8K.ythokabym1.gaGA_7fZPRpU7hDfOMmv1jCGw_hP4qFZ5d8ajiRss5eGoM5nx0TQqPXOPg_YTxM4WMLBsPOQx8M4MCRd5g5blAP..EVEKKuEgpqCfQIYXIhQcFPd41RSs_qqJZMet1VspwXnBG3WiDQ1ZKbyFXTF7ZHiENwMLc1FobAUbByERJrjt1hsBOhuCVhHnlDkrKZXCn5e_wxr.atT2LhlPulfhR3bqUWVk.Po9RyrM72yix1CbRVpr1QKyIKHosq12JGAvO09S5cbr9gfRbJn5kkyqxMyznDsv4FSEuCgIX9g77NddjkMrIifd5O3UGDM_4AOO4zmPGH0K_BzfHBwLgNsKAheyVk5Rfis; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6ImxsOGFKYloxTlg0TVV4NksyWTg3U1E9PSIsInZhbHVlIjoiQ2NlVzJVY0owT2lycFdaTVoxQzR2bkUwekVSMXh0bzluRFFzNWRvWFRPNmROcVdYNFJnd09KdExyeTNHVXBGVmFrRS9tK1ZEWDR2WnRJcjlqWlFha1cxOW1MVHdZbXhyTXhQOTl2QmdwYUx1UnRxREFZcnNOSTFEaFROQ1k3SVZicGs3R3ZuNFh1OWdFWGRGVk92NDcyUlRCaE0vY2krcHdCTytyaWh3WXFYUi9WYzBVN3AwRkFwcER0K3NGcEhyZXAxMGd0ZlBvMEkrM1lrVTNmVUlpOFdZUGhNZllzR2RXb2IwQ2JoZXFvaz0iLCJtYWMiOiJmYmVhY2ViNjhhZGVlZGNlOTZmOTMxZjNhNWU1Y2MzNDc1YTUwMmE3NzgzZmE4YjI5YjJhMTcwOGU2N2NmNmIxIiwidGFnIjoiIn0%3D; nepsealpha_session=eyJpdiI6IkVHY2Jlc2x1RU5rRENRNDVZN2pBR2c9PSIsInZhbHVlIjoiRUJUY3BqNFd0Y0RVV3ZGYlpnMy8zTFdsTHUyRFhyOFpNMW5XeG1VeEFIRHUySmhQVmk0SGRicWk5ODNmVm5LaVY0VnBiUVdFc1h5QitTcHlvZkVZWVB0T0txZDJoakhHcm1HajRRNTN6RzdDc25MTHhGYVViMXlSaDZvallqd0siLCJtYWMiOiIxZDE3M2Y1OTQ3NmE0Zjk0MmUyNTk0ODg0MmU5MGI2MGUwODhlY2JmYWQ5ZjZhMjI0MWZkYjAzZGIxMTRiZWViIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/floorsheet/broker-picks' \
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

  3 month:
  curl 'https://nepsealpha.com/sastoshare/ajax/floorsheet/broker-picks?fsk=1777548101115&broker=58&selectedDateType=3_month' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; cf_clearance=R7lAWIRGpvYtbqDJowFDmrjrQX8ZTa7bEuHiqAOtE6I-1777604434-1.2.1.1-Yn4H55yVXz1Gx_DdoYgwvDJMXo6Ppyu9lhueXTr3apuKfBzwUoIqvuhCG6orS8K.ythokabym1.gaGA_7fZPRpU7hDfOMmv1jCGw_hP4qFZ5d8ajiRss5eGoM5nx0TQqPXOPg_YTxM4WMLBsPOQx8M4MCRd5g5blAP..EVEKKuEgpqCfQIYXIhQcFPd41RSs_qqJZMet1VspwXnBG3WiDQ1ZKbyFXTF7ZHiENwMLc1FobAUbByERJrjt1hsBOhuCVhHnlDkrKZXCn5e_wxr.atT2LhlPulfhR3bqUWVk.Po9RyrM72yix1CbRVpr1QKyIKHosq12JGAvO09S5cbr9gfRbJn5kkyqxMyznDsv4FSEuCgIX9g77NddjkMrIifd5O3UGDM_4AOO4zmPGH0K_BzfHBwLgNsKAheyVk5Rfis; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6ImxsOGFKYloxTlg0TVV4NksyWTg3U1E9PSIsInZhbHVlIjoiQ2NlVzJVY0owT2lycFdaTVoxQzR2bkUwekVSMXh0bzluRFFzNWRvWFRPNmROcVdYNFJnd09KdExyeTNHVXBGVmFrRS9tK1ZEWDR2WnRJcjlqWlFha1cxOW1MVHdZbXhyTXhQOTl2QmdwYUx1UnRxREFZcnNOSTFEaFROQ1k3SVZicGs3R3ZuNFh1OWdFWGRGVk92NDcyUlRCaE0vY2krcHdCTytyaWh3WXFYUi9WYzBVN3AwRkFwcER0K3NGcEhyZXAxMGd0ZlBvMEkrM1lrVTNmVUlpOFdZUGhNZllzR2RXb2IwQ2JoZXFvaz0iLCJtYWMiOiJmYmVhY2ViNjhhZGVlZGNlOTZmOTMxZjNhNWU1Y2MzNDc1YTUwMmE3NzgzZmE4YjI5YjJhMTcwOGU2N2NmNmIxIiwidGFnIjoiIn0%3D; nepsealpha_session=eyJpdiI6IkVHY2Jlc2x1RU5rRENRNDVZN2pBR2c9PSIsInZhbHVlIjoiRUJUY3BqNFd0Y0RVV3ZGYlpnMy8zTFdsTHUyRFhyOFpNMW5XeG1VeEFIRHUySmhQVmk0SGRicWk5ODNmVm5LaVY0VnBiUVdFc1h5QitTcHlvZkVZWVB0T0txZDJoakhHcm1HajRRNTN6RzdDc25MTHhGYVViMXlSaDZvallqd0siLCJtYWMiOiIxZDE3M2Y1OTQ3NmE0Zjk0MmUyNTk0ODg0MmU5MGI2MGUwODhlY2JmYWQ5ZjZhMjI0MWZkYjAzZGIxMTRiZWViIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/floorsheet/broker-picks' \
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


  1 year:
  curl 'https://nepsealpha.com/sastoshare/ajax/floorsheet/broker-picks?fsk=1777548101115&broker=58&selectedDateType=1_year' \
  -H 'accept: application/json, text/plain, */*' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; cf_clearance=R7lAWIRGpvYtbqDJowFDmrjrQX8ZTa7bEuHiqAOtE6I-1777604434-1.2.1.1-Yn4H55yVXz1Gx_DdoYgwvDJMXo6Ppyu9lhueXTr3apuKfBzwUoIqvuhCG6orS8K.ythokabym1.gaGA_7fZPRpU7hDfOMmv1jCGw_hP4qFZ5d8ajiRss5eGoM5nx0TQqPXOPg_YTxM4WMLBsPOQx8M4MCRd5g5blAP..EVEKKuEgpqCfQIYXIhQcFPd41RSs_qqJZMet1VspwXnBG3WiDQ1ZKbyFXTF7ZHiENwMLc1FobAUbByERJrjt1hsBOhuCVhHnlDkrKZXCn5e_wxr.atT2LhlPulfhR3bqUWVk.Po9RyrM72yix1CbRVpr1QKyIKHosq12JGAvO09S5cbr9gfRbJn5kkyqxMyznDsv4FSEuCgIX9g77NddjkMrIifd5O3UGDM_4AOO4zmPGH0K_BzfHBwLgNsKAheyVk5Rfis; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6ImxsOGFKYloxTlg0TVV4NksyWTg3U1E9PSIsInZhbHVlIjoiQ2NlVzJVY0owT2lycFdaTVoxQzR2bkUwekVSMXh0bzluRFFzNWRvWFRPNmROcVdYNFJnd09KdExyeTNHVXBGVmFrRS9tK1ZEWDR2WnRJcjlqWlFha1cxOW1MVHdZbXhyTXhQOTl2QmdwYUx1UnRxREFZcnNOSTFEaFROQ1k3SVZicGs3R3ZuNFh1OWdFWGRGVk92NDcyUlRCaE0vY2krcHdCTytyaWh3WXFYUi9WYzBVN3AwRkFwcER0K3NGcEhyZXAxMGd0ZlBvMEkrM1lrVTNmVUlpOFdZUGhNZllzR2RXb2IwQ2JoZXFvaz0iLCJtYWMiOiJmYmVhY2ViNjhhZGVlZGNlOTZmOTMxZjNhNWU1Y2MzNDc1YTUwMmE3NzgzZmE4YjI5YjJhMTcwOGU2N2NmNmIxIiwidGFnIjoiIn0%3D; nepsealpha_session=eyJpdiI6IkVHY2Jlc2x1RU5rRENRNDVZN2pBR2c9PSIsInZhbHVlIjoiRUJUY3BqNFd0Y0RVV3ZGYlpnMy8zTFdsTHUyRFhyOFpNMW5XeG1VeEFIRHUySmhQVmk0SGRicWk5ODNmVm5LaVY0VnBiUVdFc1h5QitTcHlvZkVZWVB0T0txZDJoakhHcm1HajRRNTN6RzdDc25MTHhGYVViMXlSaDZvallqd0siLCJtYWMiOiIxZDE3M2Y1OTQ3NmE0Zjk0MmUyNTk0ODg0MmU5MGI2MGUwODhlY2JmYWQ5ZjZhMjI0MWZkYjAzZGIxMTRiZWViIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/floorsheet/broker-picks' \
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


