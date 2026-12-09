"""Lifecycle-aware visualization of tokenized real-world asset transfers.

`rwa-lens` turns the frames that `rwa-liquidity` produces into a JSON bundle for
a static web page. It adds no new measurement: every transfer is classified by
`rwa_liquidity.paper.categorize`, every issuer and intermediary address comes
from a known-addresses file in `rwa-liquidity`'s schema, and every panel figure
is read from `rwa-liquidity`'s `paper/panel.csv`. What it adds is the evidence
and the structure the page needs to draw them:

* an address role for every node (boundary, issuer, intermediary, holder),
* the evidence behind every label (convention, documentation, exclusion),
* the turnover decomposition as an ordered ladder of rule steps, and
* the ownership coverage decomposition with the excluded contracts named.
"""

__version__ = "0.1.0"
