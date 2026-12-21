import { Controller, Get, Post, Inject } from '@nestjs/common';
import { ClientKafka, EventPattern } from '@nestjs/microservices';
import { InjectQueue } from '@nestjs/bullmq';

@Controller('api/v1/orders')
export class OrdersController {
  constructor(
    @Inject('KAFKA_CLIENT') private readonly kafka: ClientKafka,
    @InjectQueue('order-emails') private readonly emailQueue: unknown,
  ) {}

  @Get()
  listOrders() {
    return [];
  }

  @Post()
  createOrder() {
    this.kafka.emit('order.created', { orderId: 'ord_1' });
    return { ok: true };
  }

  @EventPattern('billing.settled')
  handleBillingSettled() {
    return;
  }
}
