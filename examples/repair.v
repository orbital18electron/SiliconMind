// Four additional training designs, followed by a held-out saturating adder.
module popcount(input clk, input [31:0] data, output reg [5:0] count);
  integer i;
  reg [5:0] total;
  always @* begin
    total = 0;
    for (i=0;i<32;i=i+1) total = total + data[i];
  end
  always @(posedge clk) count <= total;
endmodule

module arbiter(input clk, input [15:0] req, input [15:0] mask, output reg [15:0] grant);
  wire [15:0] filtered = req & mask;
  wire [15:0] ready = |filtered ? filtered : req;
  always @(posedge clk) grant <= ready & (-ready);
endmodule

module timer(input clk, enable, load, input [23:0] preset, output reg [23:0] value);
  always @(posedge clk)
    if (load) value <= preset;
    else if (enable && |value) value <= value - 1'b1;
endmodule

module distance(input clk, input [11:0] a,b, output reg [11:0] delta);
  reg [11:0] x,y;
  always @(posedge clk) begin
    x <= a;
    y <= b;
    delta <= x > y ? x-y : y-x;
  end
endmodule

module satadd(input clk, input [15:0] a,b, output reg [15:0] sum);
  reg [15:0] x,y;
  wire [16:0] wide = {1'b0,x}+{1'b0,y};
  always @(posedge clk) begin
    x <= a;
    y <= b;
    sum <= wide[16] ? 16'hffff : wide[15:0];
  end
endmodule
