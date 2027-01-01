A local replica receives {"rows":[{"key":"a","rev":2,"value":"ok"}, ...]}.
For each distinct key choose the highest revision, with the last input row winning a tie.
A null value at the winning revision removes that key. The empty string is a real value.
Return a JSON object mapping surviving keys to values, or {} if none survive.
Keys are nonempty ASCII letters, case sensitive. Revisions are signed 32-bit integers.
Values are strings or null. Each request starts fresh.
Example input {"rows":[{"key":"A","rev":1,"value":"x"},{"key":"A","rev":1,"value":null}]}
Example output {}
