import { Processor, WorkerHost } from '@nestjs/bullmq';

@Processor('order-emails')
export class OrderEmailWorker extends WorkerHost {
  async process() {
    return;
  }
}
