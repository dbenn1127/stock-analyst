"""Paper desk: a paper account that an agent trades by written orders.

Who does what:

    the engine (this package)   keeps the account, fills orders at the next open with the real
                                prices and the cost model, enforces the limits, and writes every
                                number the agent sees. Same inputs, same result.
    the agent (Claude)          reads tonight's packet (account, candidates, market, limits) and
                                writes tomorrow's orders with a reason for each. It never states a
                                price or a result of its own; anything it wants to know it asks
                                for (`lookups`) and the engine answers in the next packet.
    Derek                       reads the nightly note, clears a halt, and decides everything
                                about real money. There is no broker connection.

Nightly order (after the close, on the machine that has the data):

    1. settle   fill last night's orders at today's open, value everything at today's close,
                check the loss limits                                    (account.settle)
    2. packet   write runs/desk/packet.md and packet.json for tonight    (packet.build)
    3. book     the no-judgment candidates book takes its own orders       (book.nightly)
    4. decide   the agent writes runs/desk/orders/<today>.json           (agent.decide)

Orders are written before the outcome is known and are never edited afterwards: a file whose
`decided_at` is not before the open it would fill at is refused. This is a forward paper record.
It is not a backtest and it spends no test; how it is judged is the testing lead's rule
(config/desk/README.md).
"""
