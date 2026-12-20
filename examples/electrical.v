// Parallel CRC-16 update (polynomial 0x1021), eight data bits per clock.
module crc16(input clk, input reset, input [7:0] din, output reg [15:0] crc);
  reg [15:0] next;
  integer i;
  always @* begin
    next = crc;
    for (i=7; i>=0; i=i-1)
      next = {next[14:0],1'b0} ^ ((next[15] ^ din[i]) ? 16'h1021 : 16'h0);
  end
  always @(posedge clk)
    if (reset) crc <= 0;
    else crc <= next;
endmodule

// Registered priority encoder. The highest asserted request wins.
module priority32(input clk, input [31:0] requests,
                  output reg [4:0] index, output reg valid);
  reg [31:0] pending;
  integer j;
  always @(posedge clk) begin
    pending <= requests;
    valid <= |pending;
    index <= 0;
    for (j=0; j<32; j=j+1)
      if (pending[j]) index <= j[4:0];
  end
endmodule
