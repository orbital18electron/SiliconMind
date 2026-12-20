// Registered arithmetic, storage and steering workloads.
module mac16(input clk, reset, input [15:0] a, b, output reg [35:0] sum);
  reg [15:0] x, y;
  always @(posedge clk) begin
    x <= a;
    y <= b;
    if (reset) sum <= 0;
    else sum <= sum + x*y;
  end
endmodule

module bank64(input clk, we, input [5:0] waddr, ra, rb, input [15:0] din,
              output reg [15:0] a, b);
  reg [15:0] mem [0:63];
  always @(posedge clk) begin
    if (we) mem[waddr] <= din;
    a <= mem[ra];
    b <= mem[rb];
  end
endmodule

module shift64(input clk, input [63:0] din, input [5:0] amount,
               input left, output reg [63:0] result);
  reg [63:0] data;
  reg [5:0] sh;
  reg dir;
  always @(posedge clk) begin
    data <= din;
    sh <= amount;
    dir <= left;
    result <= dir ? (data << sh) : (data >> sh);
  end
endmodule
