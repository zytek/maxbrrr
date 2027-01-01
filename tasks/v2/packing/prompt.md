# Pack a shipment

The input gives an integer box capacity and a list of item sizes. Each item must be shipped whole, exactly once. Use the **fewest possible boxes**. All boxes have the same capacity and the sum of sizes in a box may equal its capacity.

Return an array of nonempty arrays, one per box. Each inner array holds the **zero-based integer indices** of its items in the original sizes list. Equal-sized items still have distinct indices. The order of boxes and order within a box do not matter. Any legal packing with the minimum number of boxes is accepted. For no items return [].

The capacity is between 1 and 100 inclusive. There are 0 to 12 items, each an integer between 1 and capacity inclusive.

For input `{"capacity":10,"sizes":[4,4,6,6]}`, both `[[0,2],[1,3]]` and `[[3,0],[2,1]]` are optimal. The packing `[[0,1],[2],[3]]` respects the capacity but uses an extra box.
