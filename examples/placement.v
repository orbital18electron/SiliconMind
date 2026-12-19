module accum(input clk, input reset, input [7:0] sample, output reg [15:0] sum);
always @(posedge clk) if (reset) sum<=0; else sum<=sum+sample;
endmodule
module fifo(input clk, input reset, input push, input pop, input [7:0] din, output [7:0] dout, output full, output empty);
reg [7:0] mem [0:3];
reg [2:0] head, tail;
assign empty = head==tail;
assign full = head==(tail^3'b100);
assign dout=mem[head[1:0]];
always @(posedge clk) begin
 if (reset) begin head<=0;tail<=0;end
 else begin
 if (push && !full) begin mem[tail[1:0]]<=din;tail<=tail+1;end
 if (pop && !empty) head<=head+1;
 end
end
endmodule
