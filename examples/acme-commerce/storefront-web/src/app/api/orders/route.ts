export async function GET() {
  const res = await fetch(`${process.env.ORDERS_API_URL}/api/v1/orders`);
  return Response.json(await res.json());
}
