# Engineering instructions

- This is a public, independent, offline network analysis project. Never add
  employer code, production topologies, credentials, real customer data or
  confidential device outputs.
- Keep LFA calculations grounded in RFC 5286. Use strict inequalities; do not
  conflate post-convergence reachability with local repair.
- Support reproducible synthetic fixtures and ensure coverage denominators are
  explicitly documented, especially ECMP and node-failure exclusions.
- Never add live polling or configuration writes to this offline toolkit.
- Maintain Python 3.9+ compatibility and zero external runtime dependencies
  unless there is an explicitly reviewed reason to change them.
- Run `python3 -m unittest -v` and the bundled example before every commit.
- Use meaningful commits and review branches. Do not create artificial
  activity, stars or contributions to inflate project reach.
