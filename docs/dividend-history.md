Dividend history of all stocks for the last 10 years. Dividend history is in the props.book_trend attribute. Extract the required data for buy watchlist only. Don't overcomplicate. Include all attribute information in the ai payload of each object.

Eg. 
{
    "fiscal_year": "2072\/2073",
    "bonus": "20",
    "cash": "1.05",
    "total": "21.05",
    "payout_ratio": "39.874976321273",
    "yoy_growth": "33.312222925902",
    "calc_date": "2026-04-30",
    "symbol": "ADBL"
},
{
    "fiscal_year": "2074\/2075",
    "bonus": "6",
    "cash": "15.053",
    "total": "21.053",
    "payout_ratio": "57.038742888106",
    "yoy_growth": "0",
    "calc_date": "2026-04-30",
    "symbol": "ADBL"
},

Here is the request curl:
curl 'https://nepsealpha.com/sastoshare/dividend-book/book-trend?xs=2245-58213' \
  -H 'accept: text/html, application/xhtml+xml' \
  -H 'accept-language: en-GB,en;q=0.9,ne-NP;q=0.8,ne;q=0.7,en-US;q=0.6' \
  -H 'content-type: application/json' \
  -b '_ga=GA1.1.1326837622.1725464838; _ga_LBBQFT2KX1=GS2.1.s1754305458$o29$g1$t1754305808$j36$l0$h0; remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d=eyJpdiI6Im1JN1NuRllyVjRTUVN1MmxFeUZxMEE9PSIsInZhbHVlIjoiZ0dTVmx4YW02TmZvTEl6a2ZJek81UEl2Rkk0WlNvR1UxNDVYTHBOVkg3U2NzRVVuYlFCSEgyMkh0SW52OS9PMFNtTTJVdWw1SHFVOUdjaVh1V0hOUVo4T1RWYU45OXdHREZjUXI5S3Vpamx6QkR4Uk95WW43c3E2N1RoWXNWb05KRVBxN0RwdmhwVE1sSkkxZmJxem0xZlZZc2NEWnowY25ucDhMWGlCS0RqRjFkSmRDZDdqY2FFakZQcXJVU0xqQy9KcTA4Ny9Zd2J4QlN2a1puWnl5TjJ3VWlMNDBtYU9UWnpKVVJQaGIvRT0iLCJtYWMiOiIzZDQ0YTMyNDVlNmE0Mjg5MTYwY2E2MjU1NjVlMjM0YzYxMzJiMTExMjIyY2ZjMjU4ZDc3NTI5YzZkNDQ1OWJjIiwidGFnIjoiIn0%3D; cf_clearance=OifWa2jlmp2QlLXsbpTySWJfPat5WSHl82l.GcnGjuY-1777654840-1.2.1.1-3Ge5uiDkLfqjnLTfCg2dhxI3j1ar6cafJMEQfDyuLBZ08qRX4pLeV8uEoLtyuAjA5PHzLzH_S6XDAbjCINHhwvcwF7xF7cJbtKHz46BUNVDAnMEmmXC165rrEKCxf3nDcbq5C5PzDw.x8elVGGzoa_UZh1sMpEYOUrBakLbpVRVtxcVnNmKWHkUYIk0phrA7tr.N2zqjt7o8fsYOdVd5mjqdKNWgiNXjEWGUZ6KDNp1NY6EN8ETYAXexyfUroGUSfVKKcpMtD6_cpKbR0xhdodYSEOJ1nachtK7w0YYy40_uvEm.7Zl_j5GoDU5o8PZMcBFgpE6HhpqHofDy.HjCyewCb86QdzXtXUXPup61uhDSmupJ4.BJu3nv9rLPOGPAt9WkcrxXd71FfvTErI0TiPhWnCBEnFYadEOe1AtTZPk; nepsealpha_session=eyJpdiI6InhEQVVRMEtHRnFqV3JPWDV0YXNOMVE9PSIsInZhbHVlIjoiaGQxdld0czlXV2F5U29saTVMRTYwV1dXVkpXdkFuN0p1djNZaVdiQzBwUkdGb2ZRemM5MTRYNFNjNGxLOVAvNDBydGVzQStmbDBwZ0hIejIyeVNnQXdRSFJqYStQWmVROHlmbUlxMWlXUVRkcXJwQzdwcVpmWDdaYnVUb0ErcksiLCJtYWMiOiJkZDc3YjhkYjVjNWExY2JiMmZkNGJmYTJhYzMzODJmYmMzOTIzZTNhY2M3YzI2N2E3NWI3MDdiNGM0NzM5ZTMwIiwidGFnIjoiIn0%3D' \
  -H 'priority: u=1, i' \
  -H 'referer: https://nepsealpha.com/sastoshare/growth-comparison?xs=2245-58213' \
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
  -H 'x-inertia: true' \
  -H 'x-inertia-version: 4bb971092e7e75558cf16ff447cf0941' \
  -H 'x-requested-with: XMLHttpRequest'


Response Format:

{
    "component": "DividendBook\/BookTrend\/index",
    "props": {
        "errors": {},
        "flash": {
            "message": null
        },
        "system_time": "2026-05-01 22:46:04",
        "EXPIRE_NOTICE_DAYS": 8,
        "feedback_counts": 0,
        "smx_passport": "diyUKM3a5afo6ETKOJqknBMM7rVtEfM6SPIc05E4",
        "favorite_menus": [
            
        ],
        "isMarketOpen": false,
        "book_trend": [
            {
                "fiscal_year": "2069\/2070",
                "bonus": "0",
                "cash": "5",
                "total": "5",
                "payout_ratio": null,
                "yoy_growth": null,
                "calc_date": "2026-04-30",
                "symbol": "NMBCAP"
            },
            {
                "fiscal_year": "2069\/2070",
                "bonus": "3.7",
                "cash": "0",
                "total": "3.7",
                "payout_ratio": null,
                "yoy_growth": null,
                "calc_date": "2026-04-30",
                "symbol": "ACEDBL"
            }
        ],
        "allSymbols": [
            
        ]
    },
    "url": "\/sastoshare\/dividend-book\/book-trend?xs=2245-58213",
    "version": "4bb971092e7e75558cf16ff447cf0941",
    "encryptHistory": false,
    "clearHistory": false
}