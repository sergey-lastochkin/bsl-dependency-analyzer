# Architecture

`Index` holds definitions and typed evidence edges. Parsing produces direct facts only. Indirect reachability is derived separately, preserving confidence and source evidence. Reverse traversal answers “who depends on changed node”; cycles use visited/active sets. Risk and test recommendation consume the graph but remain independent policies. The corpus generator creates scale deterministically at test time.
