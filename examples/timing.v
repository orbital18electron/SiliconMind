// Registered multiply-accumulate datapath and 16-word synchronous queue.
module mac8(input clk, input reset, input [7:0] a, b, output reg [19:0] sum);
reg [7:0] x,y;
always @(posedge clk) begin
  x <= a;
  y <= b;
  if (reset) sum <= 0;
  else sum <= sum + x*y;
end
endmodule

module fifo16(input clk, input reset, input push, pop, input [7:0] din,
              output [7:0] dout, output full, empty);
reg [7:0] mem [0:15];
reg [4:0] head, tail;
assign empty = head==tail;
assign full = head==(tail^5'b10000);
assign dout=mem[head[3:0]];
always @(posedge clk) begin
  if (reset) begin head<=0; tail<=0; end
  else begin
    if (push && !full) begin mem[tail[3:0]]<=din; tail<=tail+1; end
    if (pop && !empty) head<=head+1;
  end
end
endmodule
