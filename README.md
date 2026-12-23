# ab-test-analyzer

You showed half your visitors a new checkout page, and more of them bought something. Is the new page better, or was it luck? Give this the numbers and it says so in plain words, with how big the change could really be. It also looks for the mistakes that make a test worthless, and works out how many users the next one needs.

```
$ abtest file examples/checkout.csv --metric bought --metric spent --before spent_before

bought: new is higher than old (+24.6%), most likely by between +10.7% and +40.3%.
spent: new is higher than old (+18.0%), most likely by between +2.1% and +36.9%.

                old   other    difference                      could be       p-value
bought, new  12.38%  15.43%  +3.05 points  +1.42 points to +4.68 points  under 0.0001
spent, new    164.2   193.8        +29.59               +3.64 to +55.54        0.0106

old: 4,436 users, new: 4,564 users, 14 days
With 2 comparisons, each has to get under 0.025.
spent: what was known from before took away 16% of the noise.
```

With `--page report.html` you get the same as a page to pass around:

![The report](docs/report.png)

## Try it

It needs Python 3.12 or newer and nothing else.

```bash
pip install .
abtest rates 480/10000 560/10000                        # two rates, straight from the numbers
abtest file examples/checkout.csv --page report.html    # a table of users
abtest plan --rate 12% --lift 10% --per-day 1500        # how long will the next test take?
```

A table needs the columns `user` and `group`, and one for each thing you measure. `day` is optional. There can be several rows for a user.

## What it looks out for

- **Lost users.** If you meant to divide users equally and got 5,000 and 5,500, something is losing them, and those who are left can't be compared. It says so before anything else.
- **Looking too early.** Look at a test every day, stop when the p-value drops under 0.05, and you'll be fooled far more often than 5% of the time: in a simulation of two versions that are exactly alike, 24% of daily lookers found a "winner" within two weeks. Say `--planned 10000`, the size you planned for, and it uses ranges that stay right however often you look. In the same simulation they were fooled 1% of the time. The price is a wider range. The picture shows both.
- **Many comparisons.** Compare ten versions and one of them soon looks good by luck. With several comparisons each needs more proof, and the ranges get wider to match.
- **Visits that aren't users.** Someone's ten visits are alike. Everything is added up by user before it's compared.
- **Users who saw both versions,** a few big spenders who decide the average (`--cap 0.99`), too few who did it, and tests that didn't run for whole weeks.
- **Differences too small to matter.** `--worth 2%` tells it what you'd care about. Then it can also say that there's no difference that matters, which isn't the same as "not settled".

`--before` takes something known of each user from before the test, such as last month's spending. Someone who spends a lot will do so with either page. Taking that out leaves less noise, so the same users can show a smaller change (the method is called CUPED).

## The methods

| | |
|---|---|
| rates | Miettinen and Nurminen's score test, with its intervals for the difference and for the ratio |
| averages | Welch's t-test, and Fieller's interval for the ratio |
| looking early | the normal mixture confidence sequence |
| sizes of the groups | the chi-square test |
| several comparisons | Bonferroni's correction |

A p-value and its intervals always come from the same test, so they never disagree about whether "no difference" is possible.

## How it's tested

```bash
pip install . pytest scipy statsmodels
pytest
```

- **Against scipy and statsmodels**, on a hundred random cases, some with groups of 12 and some with 40,000. One interval is checked by climbing the likelihood directly instead, because statsmodels' formula for it differs from the published one.
- **Against the truth.** Thousands of made-up tests with a known answer: alike versions are called different 5% of the time, the ranges hold the real value 95% of the time, and tests of the planned size find what they were planned for 80% of the time.

## What it can't do

It can't tell whether users were divided at random, or whether the thing you measure is the thing that matters. The method for looking early is meant for groups of a few hundred users and up. So are the intervals for averages when a few users spend far more than the rest.

## Licence

MIT
